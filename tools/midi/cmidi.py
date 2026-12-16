"""Send MIDI realtime / SPP to the SP-16 and capture its MIDI OUT, via macOS CoreMIDI (ctypes, nothing to install).
Usage: python3 cmidi.py ports
       python3 cmidi.py run <dest_index> "<cmds>" [log]
cmds, separated by ';':  start | cont | stop | spp <16ths> | clock <bpm> <secs> | wait <secs> | note <n> <vel>
Captures every source the whole time; prints 'IN <t> <src> <hex>' and 'OUT <t> <hex>' (t = seconds since run start; clock
bytes are summarised per second as 'IN-F8 <t> <src> <count>' to keep logs short)."""
import ctypes as C, ctypes.util as U, sys, time, threading
cm = C.cdll.LoadLibrary(U.find_library('CoreMIDI')); cf = C.cdll.LoadLibrary(U.find_library('CoreFoundation'))
cf.CFStringCreateWithCString.restype = C.c_void_p; cf.CFStringCreateWithCString.argtypes = [C.c_void_p, C.c_char_p, C.c_uint32]
cf.CFStringGetCString.argtypes = [C.c_void_p, C.c_char_p, C.c_long, C.c_uint32]
for f in ('MIDIGetSource', 'MIDIGetDestination'): getattr(cm, f).restype = C.c_uint32
UTF8 = 0x08000100
def cfs(s): return cf.CFStringCreateWithCString(None, s.encode(), UTF8)
NAME = C.c_void_p.in_dll(cm, 'kMIDIPropertyDisplayName')
def name(e):
    s = C.c_void_p(); cm.MIDIObjectGetStringProperty(C.c_uint32(e), NAME, C.byref(s)); b = C.create_string_buffer(256)
    cf.CFStringGetCString(s, b, 256, UTF8); return b.value.decode()
srcs = [cm.MIDIGetSource(i) for i in range(cm.MIDIGetNumberOfSources())]
dsts = [cm.MIDIGetDestination(i) for i in range(cm.MIDIGetNumberOfDestinations())]
if sys.argv[1] == 'ports':
    for i, s in enumerate(srcs): print('src', i, name(s))
    for i, d in enumerate(dsts): print('dst', i, name(d))
    sys.exit()

class Packet(C.Structure):
    _pack_ = 4
    _fields_ = [('timeStamp', C.c_uint64), ('length', C.c_uint16), ('data', C.c_ubyte * 256)]
class PacketList(C.Structure):
    _pack_ = 4
    _fields_ = [('numPackets', C.c_uint32), ('packet', Packet)]
READPROC = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_void_p)
T0 = time.time(); lock = threading.Lock()
logf = open(sys.argv[4], 'w') if len(sys.argv) > 4 else None
def log(s):
    with lock:
        print(s, flush=True)
        if logf: logf.write(s + '\n'); logf.flush()
f8 = {}
def on_read(pl, refcon, srcref):
    t = time.time() - T0; src = srcref or 0
    n = C.cast(pl, C.POINTER(C.c_uint32))[0]; off = 4
    base = C.cast(pl, C.c_void_p).value
    for _ in range(n):
        ln = C.c_uint16.from_address(base + off + 8).value
        data = bytes((C.c_ubyte * ln).from_address(base + off + 10))
        rest = bytes(b for b in data if b != 0xF8)
        if len(rest) < len(data):
            k = (src, int(t)); f8[k] = f8.get(k, 0) + len(data) - len(rest)
        if rest: log('IN %.4f src%s %s' % (t, src, rest.hex()))
        off += 10 + ln; off = (off + 3) & ~3
cb = READPROC(on_read)
client = C.c_uint32(); cm.MIDIClientCreate(C.c_void_p(cfs('sp16test')), None, None, C.byref(client))
inport = C.c_uint32(); cm.MIDIInputPortCreate(client, C.c_void_p(cfs('in')), cb, None, C.byref(inport))
for i, s in enumerate(srcs): cm.MIDIPortConnectSource(inport, C.c_uint32(s), C.c_void_p(i))
outport = C.c_uint32(); cm.MIDIOutputPortCreate(client, C.c_void_p(cfs('out')), C.byref(outport))
dst = dsts[int(sys.argv[2])]
def send(b):
    pl = PacketList(); pl.numPackets = 1; pl.packet.timeStamp = 0; pl.packet.length = len(b)
    for i, x in enumerate(b): pl.packet.data[i] = x
    cm.MIDISend(outport, C.c_uint32(dst), C.byref(pl))
log('E run dst %s; capturing %s' % (name(dst), [name(s) for s in srcs]))
def clock(bpm, secs):
    per = 60.0 / bpm / 24; nxt = time.perf_counter(); end = nxt + secs
    while nxt < end:
        while time.perf_counter() < nxt: time.sleep(0.0003)
        send(b'\xf8'); nxt += per
for c in [x.strip() for x in sys.argv[3].split(';') if x.strip()]:
    p = c.split(); t = time.time() - T0
    if p[0] == 'start': send(b'\xfa'); log('OUT %.4f fa' % t)
    elif p[0] == 'cont': send(b'\xfb'); log('OUT %.4f fb' % t)
    elif p[0] == 'stop': send(b'\xfc'); log('OUT %.4f fc' % t)
    elif p[0] == 'spp':
        v = int(p[1]); send(bytes([0xf2, v & 0x7f, (v >> 7) & 0x7f])); log('OUT %.4f f2 %d' % (t, v))
    elif p[0] == 'clock': log('OUT %.4f clock %s bpm for %s s' % (t, p[1], p[2])); clock(float(p[1]), float(p[2]))
    elif p[0] == 'wait': time.sleep(float(p[1]))
    elif p[0] == 'note': send(bytes([0x90, int(p[1]), int(p[2])])); log('OUT %.4f note %s %s' % (t, p[1], p[2]))
time.sleep(0.3)
for (s, sec), n in sorted(f8.items(), key=lambda x: x[0][1]): log('IN-F8 %d src%s %d' % (sec, s, n))
log('E done')
