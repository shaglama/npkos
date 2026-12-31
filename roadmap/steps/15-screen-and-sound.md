# M15: Screen, sound, and a desktop

What a person sees and hears. The kernel's part is Linux's interface for screens (DRM), input, sound (ALSA) and cameras. On top run the same desktops as on Linux, and npkos's own.

**Ends with**: npkos boots into a Wayland desktop on a real computer, plays a video with sound in a browser, and shows a program made with npkgui.

**Read first**: [Devices and drivers](../architecture.md#devices-and-drivers), Linux's documents on [DRM's interface](https://docs.kernel.org/gpu/drm-uapi.html) and [mode setting](https://docs.kernel.org/gpu/drm-kms.html), and decision [D12](../decisions.md#d12-graphics-cards-run-in-a-virtual-machine-at-first).

Without a driver for the graphics card everything is drawn by the processor (Mesa's `llvmpipe`). That is enough for a desktop, not for games.

[M15.16](#m1516-the-experiment-for-graphics-cards) needs nothing but Linux. The earlier somebody does it, the better: D12 rests on its answer.

### M15.1 Screens

**After** M7.13, M7.24, M9.14

**Files** `src/drivers/screen/{core,objects,atomic,memory}.npk`, `src/linux/ioctl_drm.npk`, `tests/linux/drm.c`

**Do** `/dev/dri/card0`: connectors, encoders, CRTCs, planes, framebuffers, properties and blobs, each with a number and an owner. The state of the whole screen is one value. An atomic request makes a new one from the old one, checks it, and publishes it or refuses all of it. The old calls (`SETCRTC`, `PAGE_FLIP`, `CURSOR`, `DIRTYFB`) are translated into that. Events when a picture is on the screen, with time and count.

Memory for pictures: dumb buffers that a program can map, with handles per open file. Master and authentication, leases, `drm_client` capabilities. About 60 `ioctl`s; `abi/drm.toml` holds their structures. A picture's size, format and pitch come from a program: all sums as `tbb64`.

A driver is a trait: which modes, check a state, show a state, cursor.

First driver: one without hardware, like Linux's `vkms`, that computes a checksum of the picture. So tests run anywhere. `igt` reads these checksums in debugfs, from `dri/0/crtc-0/crc/`.

**Done when** `modetest`, `kmscube` in software and the generic tests of `igt-gpu-tests` run on the driver without hardware as on `vkms`.

**Must catch** a framebuffer whose last line lies beyond its memory.

**State** open

### M15.2 The virtio screen

**After** M9.10, M15.1

**Files** `src/drivers/virtio/gpu.npk`

**Read** the virtio standard, 5.7

**Do** The card of M9.10 behind DRM: several screens, sizes from the host (EDID), a hardware cursor, changed regions only, resizing the window while running, resources made of a program's pages without a copy (blob resources).

**Done when** `weston` shows its desktop in QEMU, moving a window is smooth, and the screen follows the window's size.

**Must catch** a resource that is destroyed while the device still shows it.

**State** open

### M15.3 The picture that the firmware left

**After** M12.2, M15.1

**Files** `src/drivers/screen/simple.npk`, `src/formats/edid.npk`

**Do** The picture of [M12.2](12-native-drivers.md) behind DRM, so that a desktop can use it. One mode, one plane. Programs draw into ordinary memory, and only what has changed is copied to the screen. It works on every PC without knowing the card. In QEMU: the `bochs` interface of the standard card, which can also change modes.

When a real driver takes over the device, this one lets go of it.

**Done when** a desktop runs at the firmware's resolution on three real machines with cards from three makers.

**Must catch** reading from the framebuffer, which is a hundred times slower than writing: a counter in the test forbids it.

**State** open

### M15.4 Virtual terminals

**After** M9.10, M9.11, M15.1

**Files** `src/drivers/screen/terminals.npk`, `src/linux/ioctl_console.npk`, `tests/linux/console.c`

**Read** `ioctl_console(2)`, `console_codes(4)`, `vcs(4)`

**Do** `tty1` to `tty63`, each with its own screen of cells, switching by Ctrl+Alt+F1 and `chvt`. Graphics mode: a program takes a terminal over (`KDSETMODE`, `VT_SETMODE`) and is asked before the switch. Keyboard modes, layouts, lights, fonts, colours, `/dev/vcs`. Old programs draw through `/dev/fb0`: a small part of that interface over DRM.

Whoever hands out the devices has to know which terminal is in front: `/sys/class/tty/tty0/active` and `/sys/class/tty/console/active` say so, and `poll` reports a change. `brltty` reads the screen from `/dev/vcsa` for people who can't see it, and types through `uinput` ([M13.6](13-linux-drivers.md)).

Text is drawn by the console on any DRM driver. After a panic too, by a path without locks.

**Done when** switching between a desktop and three text terminals 1,000 times works; `setfont`, `loadkeys` and `openvt` work.

**Must catch** a program that dies in graphics mode: the keyboard and screen must come back.

**State** open

### M15.5 A first desktop

**After** M7.27, M8.8, M15.2, M15.4

**Files** `tests/suites/desktop/weston.toml`, `scripts/make-image.py`, `README.md`

**Do** The first picture that one can show to others, long before systemd runs. Alpine's packages in the archive in memory; `seatd` hands out screen, keyboard and mouse; Weston draws with its own renderer in software; `weston-terminal` has a shell. A script moves the mouse and types through QEMU's monitor.

**Done when** the picture of the screen is the stored one except for the clock; `ls`, typed in the terminal, shows its files; a recording is in the README.

**Must catch** keys that arrive at the desktop and also at the text terminal behind it: a password would end up in a shell.

**State** open

### M15.6 Sharing pictures between programs and devices

**After** M15.2

**Files** `src/files/dma_buf.npk`, `src/drivers/screen/sync.npk`, `tests/linux/dma_buf.c`

**Read** Linux's document on [buffer sharing](https://docs.kernel.org/driver-api/dma-buf.html)

**Do** A `dma-buf` is memory with a descriptor that travels between programs, the graphics card, the camera and the video decoder. Export and import (`PRIME`), mapping with its `ioctl` for the beginning and end of an access, `udmabuf` from a `memfd`, heaps (`/dev/dma_heap/system`). Fences: `sync_file`, `syncobj` with time lines, implicit fences.

**Done when** Wayland's `linux-dmabuf` protocol works between two programs with software rendering; the tests agree with Linux.

**Must catch** a fence that never comes: waiting for it must end with a time limit.

**State** open

### M15.7 Who sits at the computer

**After** M14.13, M15.4

**Files** `src/files/access_lists.npk`, `tests/suites/seat/`

**Do** Only the person in front of the machine may use screen, keyboard, sound and camera. `logind` and `seatd` do that with access lists on device files, by taking the master of DRM away and by `EVIOCREVOKE`. For the screen and for input, the kernel must make this effective at once, also for programs that have the device open. For sound and cameras Linux has no such way: there the new rights count for the next `open`, and npkos does the same.

**Done when** two users switch between their desktops, and neither can read the other's keys or see the picture.

**Must catch** a revoked descriptor that still returns events.

**State** open

### M15.8 Desktops

**After** M15.6, M15.7

**Files** `tests/suites/desktop/`

**Do** Sway, then GNOME and KDE, with Xwayland, and X.Org with its `modesetting` driver, all in software. Toolkits: GTK, Qt, SDL. Orca, which reads the screen aloud, with GNOME. Compare pictures of the screen with those of a Linux guest. Every difference goes the same way as in [M8](08-linux-userland.md).

**Done when** Debian's GNOME session starts in QEMU, a text editor is opened and closed by a script, and nothing in the journal points to the kernel.

**Must catch** a program that draws nothing but reports success.

**State** open

### M15.9 Sound

**After** M7.16, M9.3

**Files** `src/drivers/sound/{core,stream,controls,timer}.npk`, `src/linux/ioctl_sound.npk`, `tests/linux/pcm.c`

**Read** ALSA's [library documentation on PCM](https://alsa-project.org/alsa-doc/alsa-lib/pcm.html), `sound/asound.h`

**Do** `/dev/snd/controlC0`, `pcmC0D0p` and the others. A stream has a ring that the program fills, a position that the device moves, states from open to draining, and an agreement about format, rate, channels, period and buffer: ranges and lists that are narrowed step by step until both sides fit. Mapped rings with the shared status and control pages, time stamps, underruns, linked streams. Controls for volume with events, `/dev/snd/timer`, MIDI (`rawmidi`). The sequencer is [for later](../later.md).

First driver: one without hardware (`snd-dummy`), and a loop from output to input for tests.

**Done when** `aplay -l`, `speaker-test` and `alsa-lib`'s tests agree with Linux on the loop; what goes in comes out, bit by bit, at 44.1 and 192 kHz.

**Must catch** a position from the device that is larger than the buffer.

**State** open

### M15.10 Sound chips

**After** M13.3, M15.9

**Files** `src/drivers/sound/hda/*.npk`, `src/drivers/virtio/sound.npk`, `src/formats/hda.npk`

**Read** Intel's "High Definition Audio Specification", 1.0a; the virtio standard, 5.14

**Do** The controller: reset, ring buffers for commands, streams with their lists of buffers. The codec behind it is a graph of small parts: find a path from the stream to the plugs, set amplifiers and power. The firmware says which plug is where; notice when headphones are plugged in. Sound over HDMI and DisplayPort comes with the graphics card's driver ([M15.18](#m1518-the-cards-screens)), which switches these outputs on.

Many laptops need special settings. A table by the machine's numbers, from public documentation or our own tests, not copied from Linux. Newer laptops have their sound behind a signal processor: [M15.12](#m1512-sound-from-a-driver-process).

**Done when** sound works in QEMU (`intel-hda` and `virtio-sound`, compared with the recorded file) and on three real machines.

**Must catch** a graph with a circle.

**State** open

### M15.11 USB headsets

**After** M12.7, M15.9

**Files** `src/drivers/sound/usb.npk`

**Read** the USB Audio Class specifications 1.0 and 2.0

**Do** Descriptors of terminals and units, transfers at a fixed rate, the clock that the device or the host determines (feedback), volumes, both directions.

**Done when** two real headsets, also passed into QEMU, play and record for an hour without a gap. (QEMU's own `usb-audio` can only play.)

**Must catch** a feedback value that says 0 samples.

**State** open

### M15.12 Sound from a driver process

**After** M12.13, M13.8, M15.10

**Files** the package of M13.8, `src/files/vduse.npk`, `docs/`, `research/`

**Read** the virtio standard, 5.14; the documents of [Sound Open Firmware](https://thesofproject.github.io/latest/)

**Do** In most laptops with Intel's processors since about 2020, the microphones and often all sound are behind a signal processor. The program that runs on it is free, but each model is wired in another way, and Linux's drivers know how. They run in a process ([M13.8](13-linux-drivers.md)), which offers a virtio sound device: streams, plugs and volumes. The driver of M15.10 is the other side.

**First on Linux, with two laptops**, because the PCI device alone isn't enough here. Write down what else the driver wants, and how it gets into the process, which has no ACPI of its own:

- the program for the signal processor and the file that describes the wiring (`intel/sof/`, `intel/sof-tplg/` and their relatives), through [M12.13](12-native-drivers.md),
- the firmware's table about microphones (`NHLT`),
- small amplifiers on another bus (I²C, SoundWire). Only the firmware's language knows them ([M18.2](18-real-machines.md)). So begin with laptops that don't have any, where the loudspeakers hang on an ordinary HDA codec.

On Linux, VDUSE accepts only disks, network cards and file systems. That sound may come this way is an addition of npkos: say so in ["Where npkos differs from Linux"](../architecture.md#where-npkos-differs-from-linux).

**Done when** the note about Linux is in `research/`; loudspeakers, headphones and microphones of both laptops work with PipeWire on npkos.

**Must catch** a position from the process that lies beyond what it was given.

**State** open

### M15.13 Sound for the desktop

**After** M13.12, M15.8, M15.10, M15.11

**Files** `tests/suites/sound/`

**Do** PipeWire with WirePlumber, the interfaces of PulseAudio and JACK on top, Bluetooth through [M13.12](13-linux-drivers.md). It needs real-time threads with limits (`rtkit`), exact timers and `memfd`.

**Done when** a program plays while the machine compiles with all processors, for 10 minutes with a buffer of 10 ms, without a gap.

**Must catch** a scheduler change that brings gaps: the test counts them, nightly.

**State** open

### M15.14 Cameras

**After** M12.7, M15.6

**Files** `src/drivers/video/{core,uvc}.npk`, `src/linux/ioctl_video.npk`, `tests/linux/video.c`

**Read** Linux's document on [Video4Linux](https://docs.kernel.org/userspace-api/media/v4l/v4l2.html); the USB Video Class specification 1.5

**Do** `/dev/video0`: formats, sizes, rates, queues of buffers that are mapped, given by the program or shared as `dma-buf`, controls. The driver for USB cameras, which nearly all built-in ones are, too. Newer laptops have their cameras on MIPI, and those are [for later](../later.md#devices).

**Done when** QEMU passes a real camera through, and `v4l2-ctl`, `ffplay` and a browser show its picture.

**Must catch** a picture from the camera that is larger than the buffer.

**State** open

### M15.15 Graphics in three dimensions, in virtual machines

**After** M15.6

**Files** `src/drivers/virtio/gpu_3d.npk`, `src/linux/ioctl_virtgpu.npk`

**Read** the virtio standard, 5.7, on contexts and blobs; Mesa's documents on [VirGL](https://docs.mesa3d.org/drivers/virgl.html) and [Venus](https://docs.mesa3d.org/drivers/venus.html); `drm/virtgpu_drm.h`

**Do** `/dev/dri/renderD128`: contexts of the kinds that the host offers, command buffers, resources, shared memory, fences per ring. Mesa does the rest: OpenGL over the host's card, Vulkan over Venus, and native contexts, where the real driver of AMD or Intel runs in the program. Films are decoded this way, too. Computing on graphics cards (`/dev/kfd`, `/dev/accel`) doesn't come with 1.0.

Native contexts came with QEMU 11.0, in April 2026: `-device virtio-gpu-gl,hostmem=8G,blob=on,drm_native_context=on`. [QEMU's table](https://www.qemu.org/docs/master/system/devices/virtio/virtio-gpu.html) names what else has to fit. On the host that is Linux 6.13, and virglrenderer 1.1 for AMD or 1.3 for Intel; in the guest, Mesa 25.0 for AMD or 26.1 for Intel.

**Done when** `glmark2` and `vkcube` run in QEMU on the host's card, and a native context works on a host with an AMD or Intel card; `vainfo` lists the host's decoders there.

**Must catch** a fence of one context that ends the wait of another.

**State** open

### M15.16 The experiment for graphics cards

**After** nothing

**Files** `research/`, `roadmap/decisions.md`

**Do** Decision [D12](../decisions.md#d12-graphics-cards-run-in-a-virtual-machine-at-first) says that a small virtual machine with a normal Linux gets the card and draws for everybody. Try it before anybody builds on it. This takes a computer with two graphics cards and Linux, and nothing of npkos: a second virtual machine plays npkos.

The first machine gets one card through VFIO, with all of Linux's drivers. A program in it serves a virtio-gpu with native contexts; [rutabaga](https://github.com/magma-gpu/rutabaga_gfx) or `virglrenderer` do most of it. The second machine draws with Mesa's real drivers.

Questions:

- How do the requests get from one to the other? `vhost-user-gpu` here, and VDUSE on npkos? Linux's VDUSE has no graphics.
- How does memory of the card become visible to programs outside?
- How does the picture reach the screen without a copy?
- What do a frame, a start and a gibibyte of textures cost against Linux alone?
- What happens to the programs if the first machine crashes?
- What about NVIDIA's cards, whose own driver has no native contexts?

**Done when** the numbers are in `research/`, with the machine and the date, and D12 is confirmed or changed.

**Must catch** a result that hides the cost: compare a program that sends many small requests with one that sends few large ones.

**State** open

### M15.17 A graphics card, driven by Linux

**After** M13.4, M13.5, M13.16, M15.15, M15.16

**Files** a package outside of the kernel, `src/files/vduse.npk`, `docs/`

**Do** The way that M15.16 has found, on npkos: a small virtual machine with a normal Linux gets the card through VFIO, with its whole group. It offers virtio-gpu, and npkos's own driver from M15.15 is the other side. This card draws into memory, without a screen.

The machine gets nothing else from npkos: no disk, no network, and only the memory that programs share with the card. It starts within seconds, from an image that is built with its complete source like the package of [M13.8](13-linux-drivers.md).

**Done when** Vulkan's and OpenGL's conformance tests (`deqp`) have the same failures as on Linux, on one card of AMD and one of Intel; what small and large requests cost is measured and written down.

**Must catch** a program that names memory of another one in its request.

**State** open

### M15.18 The card's screens

**After** M15.3, M15.4, M15.10, M15.17

**Files** as M15.17, `src/drivers/screen/*.npk`

**Do** The plugs of the card appear in npkos as DRM connectors: modes, several screens, plugging in, colours, a changing rate, a cursor in hardware. The firmware's picture of [M15.3](#m153-the-picture-that-the-firmware-left) stays until the first one of the new driver is there, and it comes back if the machine doesn't start.

With the outputs come their sound, brightness on laptops, and `Xwayland` with the card.

**Done when** a desktop and a game run on both cards of M15.17 on two screens; a film in 4K uses the card's decoder; the time from a key to the picture is at most one frame longer than on Linux.

**Must catch** a picture that is shown before it's finished.

**State** open

### M15.19 When the graphics machine dies

**After** M13.13, M15.18

**Files** as M15.17

**Do** If the virtual machine crashes or is killed, the screen goes back to the firmware's picture or stays as it is, programs lose their context as after a reset of the card, and a new machine starts. Text and keyboard work all the time. The card is reset in between; some cards can't do that properly, so the list of [M13.9](13-linux-drivers.md) names those that work.

Sleep takes the same way: the machine lets its Linux sleep first ([M18.18](18-real-machines.md)).

**Done when** the machine is killed 100 times under a running desktop, and the desktop is back each time within 5 seconds.

**Must catch** a virtual machine that ends while programs have its memory mapped.

**State** open

### M15.20 What Wine needs

**After** M7.16, M8.11, M15.8

**Files** `src/nucleus/tables.npk`, `src/floor/x86_64/entry.asm`, `src/linux/calls_segments.npk`, `src/files/ntsync.npk`, `tests/linux/{segments,ntsync}.c`

**Read** `modify_ldt(2)`, `set_thread_area(2)`; Linux's document on [ntsync](https://docs.kernel.org/userspace-api/ntsync.html); Intel SDM volume 3A, "Protected-Mode Memory Management", on segment descriptors

**Do** Many Windows programs are for 32 bits. Wine can run them as a 64-bit process: it switches the processor to 32-bit code only while the Windows program's own instructions run. So Linux's 32-bit calls aren't needed, but a few old things are:

- **The segment for 32-bit code**, `0x23`, is present from now on. The way back to a program ([M5.4](05-first-programs.md)) accepts it and the program's own segments, only by `iretq`. Signals, `ptrace` and core files keep them; a signal handler always begins in 64 bits.
- **`modify_ldt`**: up to 8,192 segments for each address space. The nucleus makes the entries itself, always with the rights of a program, and without gates. A stack segment of 16 bits is refused: on the way back to one, the processor leaves a part of the kernel's stack pointer behind.
- **`set_thread_area`**: three entries of the GDT for each thread, with the numbers 12 to 14; when they are used up, `ESRCH`.
- **`int 0x80`** for these two calls, because Wine makes them that way: numbers 123 and 243, with addresses of 32 bits. All other numbers there answer `ENOSYS` until [M20.7](20-second-architecture.md). `seccomp` and tracers see such a call with `AUDIT_ARCH_I386`, because 123 means something else in the 64-bit table. As a 64-bit call `set_thread_area` answers `ENOSYS`, on Linux, too.
- **`/dev/ntsync`**: semaphores, mutexes and events as Windows has them, waiting for one or for all.

**Done when** Wine's own tests for `ntdll` and `kernel32` fail in the same places as on Linux; a 32-bit and a 64-bit Windows program show their windows.

**Must catch** a segment that a program made with the rights of the kernel; a filter that lets a call through because it takes the number for one of the 64-bit table.

**State** open

### M15.21 npkgui on npkos

**After** M15.3, M15.8, M15.9

**Files** `tests/suites/npkgui/`

**Do** [npkgui](https://github.com/shaglama/npkgui) and its libraries draw with the processor or with Vulkan, straight to DRM or to Wayland. [npkterm](https://github.com/shaglama/npkterm) and nitty are terminals. Run their tests on npkos, and compare the pictures with those of a Linux guest. What the libraries lack is written down for their projects, not repaired here.

A whole session in Nitpick follows in [M19.5](19-self-hosting.md).

**Done when** the tests pass as on Linux; npkterm runs with npkgui directly on DRM, without a desktop.

**Must catch** a library that quietly uses a program of the distribution.

**State** open
