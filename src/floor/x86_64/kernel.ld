/* The fixed PVH load starts at 1 MiB. Linked addresses survive a physical move. */

ENTRY(pvh_start)

KBASE = 0xffffffff80000000;

PHDRS {
    note PT_NOTE FLAGS(4);
    boot PT_LOAD FLAGS(5);
    text PT_LOAD FLAGS(5);
    rodata PT_LOAD FLAGS(4);
    data PT_LOAD FLAGS(6);
}

SECTIONS {
    . = KBASE + 0x100000;
    .note.Xen : AT(ADDR(.note.Xen) - KBASE) { image_start = .; KEEP(*(.note.Xen)) } :boot :note
    .boot.text : AT(ADDR(.boot.text) - KBASE) { *(.boot.text) } :boot
    . = ALIGN(4096);
    .text : AT(ADDR(.text) - KBASE) { text_start = .; *(.text .text.*) } :text
    . = ALIGN(4096);
    .rodata : AT(ADDR(.rodata) - KBASE) { constants_start = .; *(.rodata .rodata.*) } :rodata
    .symbols : AT(ADDR(.symbols) - KBASE) {
        kernel_symbols = .;
        *(.symbols)
        kernel_symbols_end = .;
    } :rodata
    /* Only tables_test places a constant at a 2 MiB boundary. */
    .boundary : AT(ADDR(.boundary) - KBASE) { *(.boundary) } :rodata
    . = ALIGN(4096);
    .data : AT(ADDR(.data) - KBASE) { data_start = .; *(.data .data.*) } :data
    .bss : AT(ADDR(.bss) - KBASE) { bss_start = .; *(.bss .bss.* COMMON) image_end = .; } :data

    /DISCARD/ : { *(.comment) *(.note.GNU*) *(.eh_frame*) }
}
