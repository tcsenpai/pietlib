# `pietsh`

A working Unix shell compiled into a Mondrian [Piet](https://www.dangermouse.net/esoteric/piet.html) painting.

![pietsh executable Mondrian painting](pietsh_art.png)

*`pietsh_art.png` (5074×1211 codels) is the actual executable shell program, decorated with `pietlib.art.decorate_mondrian`.*

## What is this?

`pietsh` is a real interactive shell whose REPL, parser, variable expansion, variable storage, math, Base64, and SHA-256 live inside a Piet bitmap (`pietsh_art.png`) executed by `npiet`.

Because Piet has only 17 instructions and no OS syscalls—only `stdin` and `stdout`—a pure Piet program cannot call `fork`, `exec`, `chdir`, or `open` on its own. To run real OS commands (`ls`, `git`, `vim`, pipelines), `pietsh` speaks `pietlib`'s **PHB/1** framing protocol (`\x1e<OP><PAYLOAD>\x1f`) to a thin host runner (`piet-host` from `pietlib.host`), the same boundary model used by WebAssembly + WASI.

### What runs inside the PNG vs. `piet-host`

| Inside `pietsh_art.png` (executed by `npiet`) | Inside `piet-host` (`pietlib/host.py`) |
| --- | --- |
| Main REPL loop (`while running`) | Forwards normal stdout bytes to the terminal |
| Prompt rendering (`pietsh:<cwd> [rc]$ `) | Intercepts `\x1e<OP><PAYLOAD>\x1f` syscall frames |
| `line[96]` and `exp[96]` buffers on the Piet stack | `I` (`OP_READLINE`): reads one line (`readline` on TTY) |
| `#` comment stripping and trailing-space trim | `E` (`OP_EXEC`): runs `subprocess.run(cmd, shell=True)` and returns exit code |
| `$?`, `$#`, and `$VAR` expansion (Piet KV first, OS env fallback) | `C` / `P` (`OP_CD` / `OP_PWD`): tracks working directory |
| 8-slot key-value store (`set` / `unset` / `vars`) on the Piet stack | `G` / `S` / `U`: reads/updates child process environment |
| Tokenizer and shell metacharacter detection (`\|`, `>`, `<`, `;`, `&`) | `T` / `R`: returns Unix timestamp or `/dev/urandom` bytes |
| Command dispatch via 31-bit DJB2 hash (`frame_str_switch`) | *(no shell parser, no variables, no built-ins)* |
| Pure in-Piet built-ins: `echo`, `calc`, `hex`, `b64`, padded `sha256`, `vars`, `help`, `exit` | |

## Run it

`pietsh_art.png` is checked into this directory, so you can run it directly with `npiet` and `piet-host`:

```bash
uv run piet-host examples/pietsh/pietsh_art.png
```

Or pipe a script into it:

```bash
printf 'set lang piet\necho hello $lang (rc=$?)\ncalc 48 g 18\nsha256 abc\nls -la README.md\nexit\n' \
  | uv run piet-host examples/pietsh/pietsh_art.png
```

### Running the PNG directly on `npiet` (without `piet-host`)

If you run `npiet -q examples/pietsh/pietsh_art.png` directly, the painting still executes—you simply act as the host bridge by answering the `\x1eP\x1f` (`OP_PWD`) request from stdin. Every pure built-in (`echo`, `calc`, `sha256`, `b64`, `hex`, `exit`) still runs inside `npiet`:

```bash
printf '/demo\nsha256 abc\n/demo\ncalc 2 ^ 10\n/demo\nexit\n' \
  | npiet -q examples/pietsh/pietsh_art.png | cat -v
```

```text
pietsh:^^P^_/demo$ ^^I^_ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad
pietsh:^^P^_/demo$ ^^I^_1024
pietsh:^^P^_/demo$ ^^I^_bye!
```

## Built-in commands

| Command | Executed in | Description |
| --- | --- | --- |
| `echo TEXT` | Piet | Prints expanded text (`$VAR`, `$?`, `$#`) from Piet's stack buffer |
| `set K V` / `unset K` / `vars` | Piet + OS env | Stores up to 8 variables on the Piet stack and syncs them to child OS processes |
| `calc A OP B` | Piet | Signed integer math: `+`, `-`, `*`, `/`, `%`, `g` (gcd), `^` (pow) |
| `sha256 TEXT` | Piet | FIPS 180-4 SHA-256 with in-Piet padding (up to 55 bytes) |
| `b64 TEXT` / `hex N` | Piet | RFC 4648 Base64 encoding (with `=` padding) and 32-bit lowercase hex |
| `cd [DIR]` / `pwd` | PHB/1 host | Changes or prints host working directory |
| `time` / `rand [N]` | PHB/1 host | Unix epoch timestamp and `N` (1..32) `/dev/urandom` hex bytes |
| `help` / `exit` / `quit` | Piet | Help summary or clean exit (`Ctrl-D` also exits cleanly) |
| `<anything else>` or pipelines (`\|`, `>`, `<`, `;`, `&`) | PHB/1 host | Runs on the host OS and stores the exit code in Piet's `$?` |

## Rebuild from source

```bash
uv run python examples/pietsh/build.py examples/pietsh
```
