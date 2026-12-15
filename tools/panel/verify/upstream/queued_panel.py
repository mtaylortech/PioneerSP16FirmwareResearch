"""Uninstalled host-only proposal: one explicit record, no packet synthesis or guest launch."""
import errno
import os
from qiling.os.mapper import QlFsMappedObject

DEVICE_PATH = '/dev/subucom_spi0.1'
RECORD_BYTES = 128

class QueuedPanel(QlFsMappedObject):
    def __init__(self, max_records=1):
        if not isinstance(max_records, int) or max_records < 1: raise ValueError('positive publication bound required')
        self.max_records = max_records
        self._read_fd, self._write_fd = os.pipe()
        os.set_blocking(self._read_fd, False)
        os.set_blocking(self._write_fd, False)
        self._record = None
        self.closed = False
        self._binding = None
        self.enqueued = self.delivered = 0

    @property
    def name(self): return DEVICE_PATH

    def bind(self, q, fd):
        if self.closed or self._binding is not None or not 0 <= fd < len(q.os.fd) or q.os.fd[fd] is not self:
            raise RuntimeError('panel descriptor ownership is not fresh')
        self._binding = (q, fd)

    def owns(self, q, fd):
        return (not self.closed and self._binding is not None and self._binding[0] is q and
                self._binding[1] == fd and 0 <= fd < len(q.os.fd) and q.os.fd[fd] is self)

    def fileno(self):
        if self.closed: raise OSError(errno.EBADF, 'closed panel')
        return self._read_fd

    def enqueue(self, record):
        if self.closed: raise OSError(errno.EBADF, 'closed panel')
        if not isinstance(record, bytes) or len(record) != RECORD_BYTES:
            raise ValueError('enqueue requires exactly one immutable 128-byte wire record')
        if self._record is not None: raise BufferError('single record queue is full')
        if self.enqueued >= self.max_records: raise RuntimeError('panel record allowance exhausted')
        # Synchronous emulator-side publication: queue and token cannot race a guest thread.
        if os.write(self._write_fd, b'R') != 1: raise RuntimeError('panel readiness token failed')
        self._record = record
        self.enqueued += 1

    def read(self, length):
        if self.closed: raise OSError(errno.EBADF, 'closed panel')
        if length == 0: return b''
        if length != RECORD_BYTES: raise OSError(errno.EINVAL, 'panel requires record-sized read')
        if self._record is None: raise BlockingIOError(errno.EAGAIN, 'panel queue empty')
        if os.read(self._read_fd, 1) != b'R': raise RuntimeError('panel readiness token lost')
        record, self._record = self._record, None
        self.delivered += 1
        return record

    def write(self, data): raise OSError(errno.ENOTSUP, 'panel writes outside this contract')
    def dup(self): raise OSError(errno.ENOTSUP, 'panel duplication outside this contract')
    def lseek(self, offset, origin): raise OSError(errno.ESPIPE, 'panel is not seekable')

    def close(self):
        if self.closed: return
        self.closed = True
        self._record = None
        self._binding = None
        os.close(self._read_fd)
        os.close(self._write_fd)

class PanelFactory:
    """Map this callable at the exact virtual path; never create a real device node."""
    def __init__(self, max_records=1): self.device = None; self.max_records = max_records
    def __call__(self):
        if self.device is not None: raise OSError(errno.EBUSY, 'one panel open per attempt')
        self.device = QueuedPanel(self.max_records)
        return self.device
    def close(self):
        if self.device is not None: self.device.close()

def panel_read(q, fd, buf, length, fallback):
    """Proposed first branch in guarded_read; non-panel behavior delegates exactly once."""
    obj = q.os.fd[fd] if 0 <= fd < len(q.os.fd) else None
    if not isinstance(obj, QueuedPanel): return fallback(q, fd, buf, length)
    if not obj.owns(q, fd): raise RuntimeError('unbound or aliased panel descriptor')
    try: data = obj.read(length)
    except BlockingIOError: return -11  # ARM Linux EAGAIN; Darwin host errno is 35
    except OSError as error:
        if error.errno == errno.EINVAL: return -22
        if error.errno == errno.EBADF: return -9
        raise  # Unrecognized host errors are fixture failures, never guest errno aliases
    if data: q.mem.write(buf, data)
    return len(data)
