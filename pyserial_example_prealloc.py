import json
import os
import struct
import time
import argparse
from datetime import datetime, timezone
from enum import IntEnum
import array

import serial
from jsf import Jsf32


class ControlCodes(IntEnum):
    Ack = 0x01
    Retransmit = 0x03


def must_read_full(ser: serial.Serial, buf: bytearray) -> None:
    view = memoryview(buf)
    total_read = 0
    size = len(buf)
    while total_read < size:
        n = ser.readinto(view[total_read:])
        if n == 0:
            raise IOError(f"read error after {total_read} bytes: read returned 0 bytes after {total_read}/{size}")
        total_read += n


def must_read_full_with_retry(ser: serial.Serial, buf: bytearray, num_retries: int, retry_byte: int) -> None:
    for _ in range(num_retries):
        try:
            must_read_full(ser, buf)
            return
        except IOError as e:
            write_ack(ser, retry_byte)
            print(f"Retrying read after error: {e}")
    raise IOError(f"read failed after {num_retries} retries")


def write_ack(ser: serial.Serial, ack_byte: int) -> None:
    if ack_byte == 0:
        return
    ser.write(bytes([ack_byte]))
    ser.flush()


def _format_duration(total_s: float) -> str:
    ns = round(total_s * 1e9)
    if ns == 0:
        return "0s"
    neg = ns < 0
    if neg:
        ns = -ns
    if ns < 1_000:
        result = f"{ns}ns"
    elif ns < 1_000_000:
        val = f"{ns / 1_000:.3f}".rstrip("0").rstrip(".")
        result = f"{val}µs"
    elif ns < 1_000_000_000:
        val = f"{ns / 1_000_000:.3f}".rstrip("0").rstrip(".")
        result = f"{val}ms"
    else:
        h, rem = divmod(ns, 3_600_000_000_000)
        m, rem = divmod(rem, 60_000_000_000)
        whole = rem // 1_000_000_000
        frac = rem % 1_000_000_000
        parts = ""
        if h:
            parts += f"{h}h"
        if m:
            parts += f"{m}m"
        if frac:
            parts += f"{whole}.{frac:09d}".rstrip("0") + "s"
        else:
            parts += f"{whole}s"
        result = parts
    return f"-{result}" if neg else result


def main():
    parser = argparse.ArgumentParser(
        description="Serial communication test with ACK and retransmission"
    )
    parser.add_argument("--port", required=True, help="Serial device path (required)")
    parser.add_argument("--baud", type=int, default=8_000_000, help="Baud rate")
    parser.add_argument(
        "--read-timeout",
        type=float,
        default=1.0,
        help="Serial read timeout in seconds (0 means no timeout)",
    )
    parser.add_argument(
        "--frame-size", type=int, default=2048, help="Serial read frame size in bytes per sample"
    )
    parser.add_argument(
        "--num-frames", type=int, default=1 << 24, help="Number of samples to transmit"
    )
    parser.add_argument(
        "--use-ack", action="store_true", help="ACK for each frame and retry for failures."
    )
    parser.add_argument(
        "--timings-dir",
        default="",
        help="Output directory for .bin and .json sidecar timing files; created if absent (optional)",
    )
    args = parser.parse_args()

    if args.frame_size >= 2**32:
        parser.error(f"--frame-size must be less than {2**32}")
    if args.frame_size < 0:
        parser.error("--frame-size must be non-negative")
    if args.num_frames >= 2**32:
        parser.error(f"--num-frames must be less than {2**32}")
    if args.num_frames <= 0:
        parser.error("--num-frames must be positive")
    if args.frame_size % 4 != 0:
        parser.error("--frame-size must be a multiple of 4")

    serial_port: str = args.port
    baud_rate: int = args.baud
    use_ack: bool = args.use_ack
    frame_size: int = args.frame_size
    num_frames: int = args.num_frames
    timeout = None if args.read_timeout == 0.0 else args.read_timeout

    const_ack = int(ControlCodes.Ack)
    const_retransmit = int(ControlCodes.Retransmit)
    max_retry = 5
    trim_samples = 10

    rng = Jsf32(42)
    input_buffer = bytearray(frame_size)

    timings_file = None
    timings_base_path = ""
    if args.timings_dir:
        os.makedirs(args.timings_dir, exist_ok=True)
        basename = datetime.now().strftime("%Y%m%d_%H%M%S")
        timings_base_path = os.path.join(args.timings_dir, basename)
        timings_file = open(timings_base_path + ".bin", "wb", buffering=1 << 16)

    # Preallocate values
    total_values: int = frame_size * num_frames // 4
    expected_values = array.array('L', [0] * total_values)
    for i in range(total_values):
        expected_values[i] = rng()

    current_idx: int = 0
    with serial.Serial(serial_port, baud_rate, timeout=timeout) as ser:
        ser.reset_output_buffer()
        ser.reset_input_buffer()

        print(f"Port {serial_port} opened.")

        handshake_data: bytes = (
            frame_size.to_bytes(4, byteorder="little")
            + num_frames.to_bytes(4, byteorder="little")
            + int(use_ack).to_bytes(1, byteorder="little")
        )

        written = ser.write(handshake_data)
        ser.flush()

        if written != len(handshake_data):
            raise RuntimeError(
                f"Failed to write handshake data. Expected {len(handshake_data)} bytes, wrote {written} bytes."
            )

        current_time_str = datetime.now().astimezone().isoformat(timespec="seconds")
        print(
            f"Sent handshake data:\n{frame_size} frame size, {num_frames} frames, "
            f"and using ack: {str(use_ack).lower()}. Current time is {current_time_str}. Waiting for data..."
        )

        min_ns = max_ns = sum_ns = count_ns = 0
        prev_time = 0

        start_dt = datetime.now(timezone.utc)
        start_time_ns = time.perf_counter_ns()

        for i in range(num_frames):
            if use_ack:
                must_read_full_with_retry(ser, input_buffer, max_retry, const_retransmit)
                write_ack(ser, const_ack)
            else:
                must_read_full(ser, input_buffer)

            now = time.perf_counter_ns()

            if i > 0:
                diff = now - prev_time
                if timings_file is not None:
                    timings_file.write(struct.pack("<q", diff))

                if i > trim_samples:
                    if count_ns == 0:
                        min_ns = diff
                        max_ns = diff
                        sum_ns = diff
                        count_ns = 1
                    else:
                        if diff < min_ns:
                            min_ns = diff
                        if diff > max_ns:
                            max_ns = diff
                        sum_ns += diff
                        count_ns += 1

            prev_time = now

            for j, (received_sample,) in enumerate(struct.iter_unpack("<I", input_buffer)):
                expected_sample = expected_values[current_idx]
                if received_sample != expected_sample:
                    raise ValueError(
                        f"[Frame ({i}), Value ({j})] Write failed: Received {received_sample} value instead of expected {expected_sample}"
                    )
                current_idx += 1

        end_time_ns = time.perf_counter_ns()
        end_dt = datetime.now(timezone.utc)

    end_time_str = end_dt.astimezone().isoformat(timespec="seconds")
    print(f"All data received. Current time: {end_time_str}")

    elapsed_ns = end_time_ns - start_time_ns
    elapsed_s = elapsed_ns / 1e9
    print(f"Elapsed time for the entire test: {_format_duration(elapsed_s)}")

    if count_ns > 0:
        mean_ns = sum_ns / count_ns
        print(f"Min delay:  {float(min_ns):.2f} ns")
        print(f"Max delay:  {float(max_ns):.2f} ns")
        print(f"Mean delay: {mean_ns:.2f} ns")
    else:
        print("Not enough samples for timing statistics.")

    if timings_file is not None:
        timings_file.flush()
        timings_file.close()

        meta = {
            "version": 1,
            "dtype": "int64",
            "endian": "little",
            "n_frames": num_frames - 1,
            "channels": 1,
            "frame_size": frame_size,
            "use_ack": use_ack,
            "start_time": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end_time": end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "test_duration_s": elapsed_s,
        }
        with open(timings_base_path + ".json", "w") as f:
            f.write(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    main()
