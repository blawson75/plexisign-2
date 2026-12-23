"""Serial port helpers for sending plotter output directly to a cutter."""

from __future__ import annotations

import re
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


def _looks_like_usb_serial(device, description="", hwid=""):
    """Return True when pyserial metadata looks like a USB serial adapter."""
    dev = str(device or "").strip().lower()
    desc = str(description or "").strip().lower()
    hw = str(hwid or "").strip().lower()
    if dev.startswith(("/dev/ttyusb", "/dev/ttyacm", "/dev/cu.usb",
                       "/dev/cu.slab", "/dev/cu.wch", "/dev/cu.keyspan",
                       "/dev/serial/by-id/usb")):
        return True
    if any(token in hw for token in ("vid:p", "usb\\", "usb vid", "usb vid_")):
        return True
    if hw.startswith("usb") and "vid" in hw:
        return True
    adapter_terms = (
        "keyspan", "ftdi", "ft232", "prolific", "pl2303", "ch340",
        "ch341", "cp210", "silicon labs", "usb serial", "usb-serial",
        "usb to serial", "usb uart", "usb-serial adapter",
    )
    return any(term in desc for term in adapter_terms)


def list_serial_ports():
    if list_ports is None:
        return []
    out = []
    try:
        for p in list_ports.comports():
            device = str(p.device or "")
            description = str(p.description or "")
            hwid = str(p.hwid or "")
            out.append({
                "device": device,
                "description": description,
                "hwid": hwid,
                "is_usb": _looks_like_usb_serial(device, description, hwid),
            })
    except Exception:
        pass
    # Put USB adapters first (Keyspan/FTDI/etc. usually enumerate as
    # /dev/ttyUSB* or a USB VID:PID), then other ports in path order.
    out.sort(key=lambda p: (
        0 if p["is_usb"] else 1,
        0 if p["device"].lower().startswith(("/dev/ttyusb", "/dev/ttyacm")) else 1,
        p["device"].lower(),
    ))
    return out


def _flow_kwargs(flow):
    flow = (flow or "none").lower()
    return {
        "xonxoff": flow == "xonxoff",
        "rtscts": flow in ("rtscts",),
        "dsrdtr": flow == "dsrdtr",
    }


def _open_serial(port, baud=9600, flow="none", data_bits=8,
                 parity="none", stop_bits=1, timeout=2.0):
    """Open and configure a serial port using PlexiSign's framing options."""
    if serial is None:
        raise SerialSendError("pyserial is not installed")
    if not port:
        raise SerialSendError("no serial port selected")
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
        return ser
    except Exception as exc:
        raise SerialSendError(f"could not open {port}: {exc}") from exc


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
    ser = _open_serial(port, baud=baud, flow=flow, data_bits=data_bits,
                       parity=parity, stop_bits=stop_bits, timeout=timeout)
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


def parse_size_response(response, unit_mm=0.025):
    """Parse an HP-GL ``OH`` hard-clip-limit response into ``(width, height)`` mm.

    Standard HP-GL returns ``Xlow,Ylow,Xhigh,Yhigh`` in plotter units.  Some
    devices return a leading echo or just ``width,height``; both are handled.
    """
    if response is None:
        raise SerialSendError("cutter returned no size data")
    if isinstance(response, (bytes, bytearray)):
        text = bytes(response).decode("ascii", errors="replace")
    else:
        text = str(response)
    numbers = re.findall(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)", text)
    values = [float(v) for v in numbers]
    if len(values) >= 4:
        x0, y0, x1, y1 = values[-4:]
        width = abs(x1 - x0) * float(unit_mm)
        height = abs(y1 - y0) * float(unit_mm)
    elif len(values) >= 2:
        width = abs(values[-2]) * float(unit_mm)
        height = abs(values[-1]) * float(unit_mm)
    else:
        raise SerialSendError(f"could not parse cutter size response: {text.strip()!r}")
    if width <= 0 or height <= 0:
        raise SerialSendError(f"cutter reported an invalid media size: {width:g} x {height:g} mm")
    return width, height


def query_cutter_size(port, baud=9600, flow="none", data_bits=8,
                      parity="none", stop_bits=1, command="OH;",
                      unit_mm=0.025, timeout=2.0, read_timeout=0.35):
    """Ask a cutter for its loaded media/substrate size.

    Sends ``command`` (HP-GL ``OH;`` by default), reads the response and
    returns ``(width_mm, height_mm)``.  Raises :class:`SerialSendError` when
    the port cannot be opened, the command is unsupported, or the response
    cannot be parsed.
    """
    if serial is None:
        raise SerialSendError("pyserial is not installed")
    if not port:
        raise SerialSendError("no serial port selected")
    if not command:
        raise SerialSendError("this cutter profile does not support size polling")
    ser = _open_serial(port, baud=baud, flow=flow, data_bits=data_bits,
                       parity=parity, stop_bits=stop_bits, timeout=read_timeout)
    try:
        ser.write(str(command).encode("ascii", errors="replace"))
        try:
            ser.flush()
        except Exception:
            pass
        deadline = time.time() + max(0.1, float(timeout))
        buf = bytearray()
        while time.time() < deadline:
            try:
                chunk = ser.read(1)
            except Exception as exc:
                raise SerialSendError(f"serial read failed: {exc}") from exc
            if not chunk:
                if buf:
                    break
                continue
            buf.extend(chunk)
            if re.search(rb"[-+]?\d", buf):
                raw = bytes(buf)
                if raw.endswith((b";", b"\n", b"\r")):
                    break
        if not buf:
            raise SerialSendError("cutter did not respond to the size query")
        return parse_size_response(bytes(buf), unit_mm=unit_mm)
    finally:
        try:
            ser.close()
        except Exception:
            pass


# Convenient aliases for callers/UI code.
query_media_size = query_cutter_size
