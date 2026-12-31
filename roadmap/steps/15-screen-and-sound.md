# M15: Screen, sound, and a desktop

What a person sees and hears. The kernel's part is Linux's interface for screens (DRM), input, sound (ALSA) and cameras. On top run the same desktops as on Linux, and npkos's own.

**Ends with**: npkos boots into a Wayland desktop on a real computer, plays a video with sound in a browser, and shows a program made with npkgui.

**Read first**: [Devices and drivers](../architecture.md#devices-and-drivers), Linux's documents on [DRM's interface](https://docs.kernel.org/gpu/drm-uapi.html) and [mode setting](https://docs.kernel.org/gpu/drm-kms.html), and decision [D12](../decisions.md#d12-graphics-cards-run-in-a-virtual-machine-at-first).

Without a driver for the graphics card everything is drawn by the processor (Mesa's `llvmpipe`). That is enough for a desktop, not for games.

### M15.1 Screens

**After** M9.14, M7.13

**Files** `src/drivers/screen/{core,objects,atomic,memory}.npk`, `src/linux/ioctl_drm.npk`, `tests/linux/drm.c`

**Do** `/dev/dri/card0`: connectors, encoders, CRTCs, planes, framebuffers, properties and blobs, each with a number and an owner. The state of the whole screen is one value. An atomic request makes a new one from the old one, checks it, and publishes it or refuses all of it. The old calls (`SETCRTC`, `PAGE_FLIP`, `CURSOR`, `DIRTYFB`) are translated into that. Events when a picture is on the screen, with time and count.

Memory for pictures: dumb buffers that a program can map, with handles per open file. Master and authentication, leases, `drm_client` capabilities. About 60 `ioctl`s; `abi/drm.toml` holds their structures. A picture's size, format and pitch come from a program: all sums as `tbb64`.

A driver is a trait: which modes, check a state, show a state, cursor.

First driver: one without hardware, like Linux's `vkms`, that computes a checksum of the picture. So tests run anywhere.

**Done when** `modetest`, `kmscube` in software and the generic tests of `igt-gpu-tests` run on the driver without hardware as on `vkms`.

**Must catch** a framebuffer whose last line lies beyond its memory.

**State** open

### M15.2 The virtio screen

**After** M15.1, M9.10

**Files** `src/drivers/virtio/gpu.npk`

**Read** the virtio standard, 5.7

**Do** The card of M9.10 behind DRM: several screens, sizes from the host (EDID), a hardware cursor, changed regions only, resizing the window while running, resources made of a program's pages without a copy (blob resources).

**Done when** `weston` shows its desktop in QEMU, moving a window is smooth, and the screen follows the window's size.

**Must catch** a resource that is destroyed while the device still shows it.

**State** open

### M15.3 The picture that the firmware left

**After** M15.1

**Files** `src/drivers/screen/simple.npk`, `src/formats/edid.npk`

**Do** UEFI leaves a framebuffer with fixed size and format, whose address comes with the boot data ([M18.1](18-real-machines.md)). One mode, one plane; the picture is copied from ordinary memory, only what has changed, into write-combining memory. It works on every PC without knowing the card. In QEMU: the `bochs` interface of the standard card, which can also change modes.

When a real driver takes over the device, this one lets go of it.

**Done when** a desktop runs at the firmware's resolution on three real machines with cards from three makers.

**Must catch** reading from the framebuffer, which is a hundred times slower than writing: a counter in the test forbids it.

**State** open

### M15.4 Virtual terminals

**After** M15.1, M9.10, M9.11

**Files** `src/drivers/screen/terminals.npk`, `src/linux/ioctl_console.npk`, `tests/linux/console.c`

**Read** `ioctl_console(2)`, `console_codes(4)`, `vcs(4)`

**Do** `tty1` to `tty63`, each with its own screen of cells, switching by Ctrl+Alt+F1 and `chvt`. Graphics mode: a program takes a terminal over (`KDSETMODE`, `VT_SETMODE`) and is asked before the switch. Keyboard modes, layouts, lights, fonts, colours, `/dev/vcs`. Old programs draw through `/dev/fb0`: a small part of that interface over DRM.

Text is drawn by the console on any DRM driver. After a panic too, by a path without locks.

**Done when** switching between a desktop and three text terminals 1,000 times works; `setfont`, `loadkeys` and `openvt` work.

**Must catch** a program that dies in graphics mode: the keyboard and screen must come back.

**State** open

### M15.5 Sharing pictures between programs and devices

**After** M15.2

**Files** `src/files/dma_buf.npk`, `src/drivers/screen/sync.npk`, `tests/linux/dma_buf.c`

**Read** Linux's document on [buffer sharing](https://docs.kernel.org/driver-api/dma-buf.html)

**Do** A `dma-buf` is memory with a descriptor that travels between programs, the graphics card, the camera and the video decoder. Export and import (`PRIME`), mapping with its `ioctl` for the beginning and end of an access, `udmabuf` from a `memfd`, heaps (`/dev/dma_heap/system`). Fences: `sync_file`, `syncobj` with time lines, implicit fences.

**Done when** Wayland's `linux-dmabuf` protocol works between two programs with software rendering; the tests agree with Linux.

**Must catch** a fence that never comes: waiting for it must end with a time limit.

**State** open

### M15.6 Who sits at the computer

**After** M15.4, M14.12

**Files** `src/files/access_lists.npk`, `tests/suites/seat/`

**Do** Only the person in front of the machine may use screen, keyboard, sound and camera. `logind` and `seatd` do that with access lists on device files, by taking the master of DRM away and by `EVIOCREVOKE`. The kernel must make both effective at once, also for programs that have the device open.

**Done when** two users switch between their desktops, and neither can read the other's keys or see the picture.

**Must catch** a revoked descriptor that still returns events.

**State** open

### M15.7 Desktops

**After** M15.6, M15.5

**Files** `tests/suites/desktop/`

**Do** Weston, Sway, then GNOME and KDE, with Xwayland, and X.Org with its `modesetting` driver, all in software. Toolkits: GTK, Qt, SDL. Compare pictures of the screen with those of a Linux guest. Every difference goes the same way as in [M8](08-linux-userland.md).

**Done when** Debian's GNOME session starts in QEMU, a text editor is opened and closed by a script, and nothing in the journal points to the kernel.

**Must catch** a program that draws nothing but reports success.

**State** open

### M15.8 Sound

**After** M9.3, M7.16

**Files** `src/drivers/sound/{core,stream,controls,timer}.npk`, `src/linux/ioctl_sound.npk`, `tests/linux/pcm.c`

**Read** ALSA's [library documentation on PCM](https://alsa-project.org/alsa-doc/alsa-lib/pcm.html), `sound/asound.h`

**Do** `/dev/snd/controlC0`, `pcmC0D0p` and the others. A stream has a ring that the program fills, a position that the device moves, states from open to draining, and an agreement about format, rate, channels, period and buffer: ranges and lists that are narrowed step by step until both sides fit. Mapped rings with the shared status and control pages, time stamps, underruns, linked streams. Controls for volume with events, `/dev/snd/timer`, MIDI (`rawmidi`), the sequencer later.

First driver: one without hardware (`snd-dummy`), and a loop from output to input for tests.

**Done when** `aplay -l`, `speaker-test` and `alsa-lib`'s tests agree with Linux on the loop; what goes in comes out, bit by bit, at 44.1 and 192 kHz.

**Must catch** a position from the device that is larger than the buffer.

**State** open

### M15.9 Sound chips

**After** M15.8, M13.3

**Files** `src/drivers/sound/hda/*.npk`, `src/drivers/virtio/sound.npk`, `src/formats/hda.npk`

**Read** Intel's "High Definition Audio Specification", 1.0a; the virtio standard, 5.14

**Do** The controller: reset, ring buffers for commands, streams with their lists of buffers. The codec behind it is a graph of small parts: find a path from the stream to the plugs, set amplifiers and power. The firmware says which plug is where; notice when headphones are plugged in. The digital output of graphics cards.

Many laptops need special settings. A table by the machine's numbers, from public documentation or our own tests, not copied from Linux. Newer laptops have their sound behind a signal processor (SOF): those use a driver process.

**Done when** sound works in QEMU (`intel-hda` and `virtio-sound`, compared with the recorded file) and on three real machines.

**Must catch** a graph with a circle.

**State** open

### M15.10 USB headsets

**After** M15.8, M12.5

**Files** `src/drivers/sound/usb.npk`

**Read** the USB Audio Class specifications 1.0 and 2.0

**Do** Descriptors of terminals and units, transfers at a fixed rate, the clock that the device or the host determines (feedback), volumes, both directions.

**Done when** QEMU's `usb-audio` and two real headsets play and record for an hour without a gap.

**Must catch** a feedback value that says 0 samples.

**State** open

### M15.11 Sound for the desktop

**After** M15.9, M15.7

**Files** `tests/suites/sound/`

**Do** PipeWire with WirePlumber, the interfaces of PulseAudio and JACK on top, Bluetooth through [M13.12](13-linux-drivers.md). It needs real-time threads with limits (`rtkit`), exact timers and `memfd`.

**Done when** a program plays while the machine compiles with all processors, for 10 minutes with a buffer of 10 ms, without a gap.

**Must catch** a scheduler change that brings gaps: the test counts them, nightly.

**State** open

### M15.12 Cameras

**After** M12.5, M15.5

**Files** `src/drivers/video/{core,uvc}.npk`, `src/linux/ioctl_video.npk`, `tests/linux/video.c`

**Read** Linux's document on [Video4Linux](https://docs.kernel.org/userspace-api/media/v4l/v4l2.html); the USB Video Class specification 1.5

**Do** `/dev/video0`: formats, sizes, rates, queues of buffers that are mapped, given by the program or shared as `dma-buf`, controls. The driver for USB cameras, which nearly all built-in ones are, too. Newer laptops with their cameras on MIPI use a driver process or have to wait.

**Done when** QEMU passes a real camera through, and `v4l2-ctl`, `ffplay` and a browser show its picture.

**Must catch** a picture from the camera that is larger than the buffer.

**State** open

### M15.13 Graphics in three dimensions, in virtual machines

**After** M15.5

**Files** `src/drivers/virtio/gpu_3d.npk`, `src/linux/ioctl_virtgpu.npk`

**Read** the virtio standard, 5.7, on contexts and blobs; Mesa's documents on [VirGL](https://docs.mesa3d.org/drivers/virgl.html) and [Venus](https://docs.mesa3d.org/drivers/venus.html); `drm/virtgpu_drm.h`

**Do** `/dev/dri/renderD128`: contexts of the kinds that the host offers, command buffers, resources, shared memory, fences per ring. Mesa does the rest: OpenGL over the host's card, Vulkan over Venus, and native contexts, where the real driver of AMD or Intel runs in the program.

**Done when** `glmark2` and `vkcube` run in QEMU on the host's card, and a native context works on a host with an AMD or Intel card.

**Must catch** a fence of one context that ends the wait of another.

**State** open

### M15.14 A real graphics card, driven by Linux

**After** M15.13, M13.16

**Files** a package outside of the kernel, `docs/`

**Do** Decision [D12](../decisions.md#d12-graphics-cards-run-in-a-virtual-machine-at-first). A small virtual machine with a normal Linux gets the card through VFIO, with all of its drivers. Inside a program serves virtio-gpu with native contexts; [rutabaga](https://github.com/magma-gpu/rutabaga_gfx) or `virglrenderer` do most of it. npkos's own virtio driver is the other side. Programs on npkos draw with Mesa's real drivers, and the machine only passes on their requests.

The questions to answer first, with an experiment on Linux alone: how the queue gets from the machine to npkos's kernel (VDUSE), how memory of the card is shown to programs, how the screen's picture is changed without a copy, what a frame costs.

If the machine crashes, the screen comes back with the simple driver, and programs lose their context, as after a reset of the card.

**Done when** a desktop and a game run on a card of AMD or Intel; the cost against Linux is measured and written down.

**Must catch** a virtual machine that ends while programs have its memory mapped.

**State** open

### M15.15 npkos's own desktop

**After** M15.3, M15.8

**Files** `tests/suites/npkgui/`, a session of its own

**Do** [npkgui](https://github.com/shaglama/npkgui) and its libraries draw with the processor or Vulkan, straight to DRM or to Wayland; [npkterm](https://github.com/shaglama/npkterm) and nitty are terminals. Run their tests on npkos. Then a session in which everything from the kernel to the window is written in Nitpick: a compositor if there is one by then, a terminal, the shell of [M19.4](19-self-hosting.md).

**Done when** such a session starts from the image, without any program in C.

**Must catch** a library that quietly uses a program of the distribution.

**State** open

### M15.16 A day with it

**After** M15.7, M15.11, M12.10

**Files** `research/`

**Do** Someone uses npkos on a real computer for a whole day: browser, mail, video call, office, editor, compiler, a USB stick, printing, sleep if [M18.5](18-real-machines.md) is there. Write down every problem, however small. Each gets a card or a line in "Where npkos differs from Linux".

Then the same with somebody who doesn't know the project.

**Done when** both reports are in `research/`.

**Must catch** what the other tests didn't: for each problem add the test that would have found it.

**State** open
