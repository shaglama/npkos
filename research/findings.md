# What npkos found out about Nitpick

For the people who work on the compiler. Each finding has a program that shows it, what npkos does instead, and what would let us stop doing that. A number is never used twice. A finding that is settled stays, with the compiler commit that settled it.

Seen with compiler `2ab8d2c4` unless a line says otherwise.

## N01: a program cannot say where its stack limit is

Every function compares the stack pointer with `%fs:0x70`. LLVM chooses that place for Linux targets. A kernel wants `%fs` left to the user's program, whose thread pointer it is, and keeps its own data at `%gs`.

- **To see it**: compile anything and look for `cmpq %fs:112, %rsp` in the assembly.
- **What npkos does**: `scripts/build.sh` lets LLVM write assembly text, changes the segment in exactly this instruction, and stops if any other `%fs` is left.
- **What would help**: an option of `npkc` for the segment and the offset, which needs a check that `npkc` emits itself or a change in LLVM.

## N02: `--extra-picky=no-wild` and `no-sys` are specified, but not built

[BUILTIN_REFERENCE.md](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/meta/specs/BUILTIN_REFERENCE.md) says that they ban manual memory and direct system calls. The compiler knows only `no-wildx`.

- **To see it**: `npkc a.npk --extra-picky=no-sys` answers `unknown argument`.
- **What npkos does**: `scripts/check-repo.py` looks for the words that belong to raw memory outside of `src/nucleus/`.
- **What would help**: both options, and a way to allow them for some modules, since a kernel has modules of both kinds.

## N03: an example of `#wild_ptr` in the reference does not compile

Section 1.5 of `MEMORY_REFERENCE.md` has `wild int8->:page = #wild_ptr<int8->>(addr);`. The compiler refuses it with ``expected `int8->`, found `int8->->` ``. `BUILTIN_REFERENCE.md` has the form that works, `#wild_ptr<int8>(addr)`.

## N04: a wildcard import costs time that grows with the square of the names

`use "./a.npk".*;` asks for each symbol of `a` by its position, and [each answer walks the list of symbols twice](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/src/frontend/symbols.npk#L1351). The names that `a` imported itself are in the list, too.

- **To see it**: generate modules of 100 one-line functions each, where every module imports the ten before it, and time `npkc`. On an Intel Xeon Gold 6146, 31 December 2026:

  | Modules | `use "./m1.npk".*;` | `use "./m1.npk".{f1_0, f1_1};` |
  | --: | --: | --: |
  | 50 | 16.2 s | 1.4 s |
  | 100 | 34.2 s | 2.1 s |
  | 200 | 70.9 s | 4.1 s |

  In a real program, npkdebug with 26,000 lines, `npkc` spent 36 of 60 samples in these two functions.
- **What npkos does**: it imports by name. `scripts/check-repo.py` refuses a wildcard.
- **What would help**: a walk over the list from one end to the other, or an array of the symbols of a scope.
