# teensy41-serial-companion-python

Python companion code for testing USB serial transfer reliability with a Teensy 4.1.

See [this blog post](https://stpr-dev.github.io/embedded/2026/05/19/teensy-usb-serial-max-speed/) for more information about why this project exists.

For the Teensy firmware, [see this repository](https://github.com/stpr-dev/teensy41-serial-test-firmware).

## Overview

This project sends a handshake to a Teensy 4.1, receives pseudo-random frames over USB serial, and verifies every byte against a locally reproduced JSF32 sequence (seed = 42). It optionally records per-frame timing data for analysis.

## Files

| File | Description |
|------|-------------|
| `pyserial_example.py` | Main test script — sends handshake, reads frames, verifies data, reports timing stats |
| `pyserial_example_prealloc.py` | Variant of the above that preallocates all expected values before the test begins |
| `jsf.py` | Pure Python JSF32/JSF64 PRNG, bit-identical to the firmware's C++ implementation |
| `benchmark_jsf.py` | Benchmarks the pure Python JSF32 RNG throughput |

## Setup

Requires Python 3.14+. Install dependencies with [uv](https://docs.astral.sh/uv/):

```
uv sync
```

Or with pip:

```
pip install pyserial numpy
```

## Usage

```
python pyserial_example.py --port <port> [options]
```

### Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `--port` | (required) | Serial device path (e.g. `COM3` on Windows, `/dev/ttyACM0` on Linux) |
| `--baud` | `8000000` | Baud rate |
| `--read-timeout` | `1.0` | Serial read timeout in seconds (`0` = no timeout) |
| `--frame-size` | `2048` | Frame size in bytes (must be a multiple of 4) |
| `--num-frames` | `16777216` | Number of frames to receive |
| `--use-ack` | off | Enable ACK mode: send ACK after each frame and retry on failure |
| `--timings-dir` | (none) | Directory to write per-frame timing `.bin` and `.json` sidecar files |

### Example

Stream 1024 frames of 4096 bytes each without ACK:

```
python pyserial_example.py --port COM3 --frame-size 4096 --num-frames 1024
```

Same test with ACK and timing output saved to `timings/`:

```
python pyserial_example.py --port COM3 --frame-size 4096 --num-frames 1024 --use-ack --timings-dir timings
```

## Timing output

When `--timings-dir` is set, two files are written per run:

- **`<timestamp>.bin`** — raw inter-frame intervals as little-endian `int64` nanoseconds (one value per frame interval, so `num_frames - 1` total)
- **`<timestamp>.json`** — metadata sidecar:
  ```json
  {
    "version": 1,
    "dtype": "int64",
    "endian": "little",
    "n_frames": 1023,
    "channels": 1,
    "frame_size": 4096,
    "use_ack": false,
    "start_time": "2026-05-20T12:00:00Z",
    "end_time": "2026-05-20T12:00:05Z",
    "test_duration_s": 5.123
  }
  ```

## Protocol

The companion program initiates each run by writing a 9-byte handshake to the Teensy:

| Bytes | Type | Description |
|-------|------|-------------|
| 0–3 | `uint32_t` LE | Frame size in bytes (multiple of 4) |
| 4–7 | `uint32_t` LE | Number of frames |
| 8 | `uint8_t` | ACK mode: `0x00` = no ACK, any other value = use ACK |

The Teensy then streams `num_frames` frames of `frame_size` bytes each. In ACK mode, the companion sends `0x01` (Ack) after each successfully received frame, or `0x03` (Retransmit) to request a retry.
