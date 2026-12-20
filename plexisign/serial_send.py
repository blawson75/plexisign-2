"""Serial port helpers for sending plotter output directly to a cutter."""

from __future__ import annotations

import time

try:
    import serial
    from serial.tools import list_ports
except Exception:  # pragma: no cover - pyserial is a normal dependency
    serial = None
    list_ports = None

FLOW_MODES = ("none", "xonxoff", "rtscts", "dsrdtr")
BAUD_RATES = (9600, 19200, 38400, 57600, 115200)
DATA_BITS = (5, 6, 7, 8)
PARITIES = ("none", "even", "odd", "mark", "space")
STOP_BITS = (1, 1.5, 2)


class SerialSendError(Exception):
    pass


def list_serial_ports():
    if list_ports is None:
        return []
    out = []
    try:
        for p in list_ports.comports():
            out.append({
                "device": p.device,
                "description": p.description or "",
                "hwid": p.hwid or "",
            })
    except Exception:
        pass
    return out


def _flow_kwargs(flow):
    flow = (flow or "none").lower()
    return {
        "xonxoff": flow == "xonxoff",
        "rtscts": flow in ("rtscts",),
        "dsrdtr": flow == "dsrdtr",
    }


def send_bytes(port, data, baud=9600, flow="none", data_bits=8,
               parity="none", stop_bits=1, chunk_size=256,
               chunk_delay=0.005, progress=None, timeout=2.0):
    """Write ``data`` to a serial port in small chunks.

    ``progress(sent, total)`` is called after each chunk.  Returns the number
    of bytes written.  Raises SerialSendError on failure.
    """
    if serial is None:
        raise SerialSendError("pyserial is not installed")
    if not port:
        raise SerialSendError("no serial port selected")
    if isinstance(data, str):
        data = data.encode("ascii", errors="replace")
    total = len(data)
    try:
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = int(baud)
        ser.bytesize = int(data_bits)
        parity_key = str(parity or "none").lower()
        parity_values = {
            "none": serial.PARITY_NONE,
            "even": serial.PARITY_EVEN,
            "odd": serial.PARITY_ODD,
            "mark": serial.PARITY_MARK,
            "space": serial.PARITY_SPACE,
        }
        if parity_key not in parity_values:
            raise ValueError(f"unsupported parity: {parity}")
        ser.parity = parity_values[parity_key]
        ser.stopbits = float(stop_bits)
        ser.timeout = float(timeout)
        ser.write_timeout = float(timeout)
        fk = _flow_kwargs(flow)
        ser.xonxoff = fk["xonxoff"]
        ser.rtscts = fk["rtscts"]
        ser.dsrdtr = fk["dsrdtr"]
        ser.open()
    except Exception as exc:
        raise SerialSendError(f"could not open {port}: {exc}") from exc
    sent = 0
    try:
        step = max(1, int(chunk_size))
        while sent < total:
            block = data[sent:sent + step]
            n = ser.write(block)
            if n is None:
                n = 0
            sent += n
            try:
                ser.flush()
            except Exception:
                pass
            if progress:
                progress(sent, total)
            if chunk_delay > 0:
                time.sleep(chunk_delay)
    except Exception as exc:
        raise SerialSendError(f"serial write failed after {sent} of {total} bytes: {exc}") from exc
    finally:
        try:
            ser.close()
        except Exception:
            pass
    return sent
