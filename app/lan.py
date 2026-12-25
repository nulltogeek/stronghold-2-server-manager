import asyncio
from hashlib import sha256
from os import pread
from pathlib import Path
from struct import calcsize, unpack
from time import monotonic


MODERNDL_SHA256 = "e9ee3c9152eaa930bd8b3d0e89855bd8515283924c16b72952ee06f20039af9d"
LOBBY_OFFSET = 0x261FBF
STOCK_CONTROLS = bytes.fromhex("88 91 48 09 00 00 88 91 88 10 00 00")
HOST_CONTROLS = bytes.fromhex("88 81 48 09 00 00 88 81 88 10 00 00")
NETWORK_MODE = 0x1ABDC6C
SPEED_OPTION = 0x86F3F4
LAN_ACTIVE = 0x7E1A55
LAN_RATE = 0x30DA184
SIMULATION_TICK = 0x13D3AAC
NETWORK_JOB = 0x1E3E066
PACING_STATE = 0x86F3B0


def supports_computer_lords(game: Path) -> bool:
    try:
        with game.open("rb") as executable:
            return sha256(executable.read()).hexdigest() == MODERNDL_SHA256
    except FileNotFoundError:
        return False


def prepare_host_game(game: Path, directory: Path) -> Path:
    """Apply the v7 host UI changes to a per-launch copy of the approved build."""
    executable = bytearray(game.read_bytes())
    if sha256(executable).hexdigest() != MODERNDL_SHA256:
        raise ValueError("Computer lords require the supported ModernDL v1.2 executable.")

    lobby = slice(LOBBY_OFFSET, LOBBY_OFFSET + len(STOCK_CONTROLS))
    if executable[lobby] != STOCK_CONTROLS:
        raise ValueError("The game executable does not match the v7 lobby controls.")
    executable[lobby] = HOST_CONTROLS

    for entry in game.parent.iterdir():
        if entry != game:
            (directory / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
    patched_game = directory / game.name
    patched_game.write_bytes(executable)
    return patched_game


async def measure_match(pid: int, game: Path, seconds: int = 30) -> dict:
    """Sample the v7 counters from the manager's own Wine child process."""
    process = Path("/proc") / str(pid)
    with (process / "mem").open("rb", buffering=0) as memory:
        for line in (process / "maps").read_text().splitlines():
            fields = line.split(maxsplit=5)
            if len(fields) == 6 and fields[2] == "00000000" and fields[5] == str(game):
                base = int(fields[0].split("-")[0], 16)
                break
        else:
            raise ValueError("Wait for Stronghold 2 to finish loading.")

        def read(offset, layout):
            size = calcsize(layout)
            data = pread(memory.fileno(), size, base + offset)
            if len(data) != size:
                raise ValueError("The game ended during measurement.")
            return unpack(layout, data)

        def settings():
            return (
                read(NETWORK_MODE, "<I")[0],
                read(LAN_ACTIVE, "<B")[0],
                read(SPEED_OPTION, "<I")[0],
                read(LAN_RATE, "<B")[0],
            )

        initial = settings()
        if initial[:2] != (2, 1):
            raise ValueError("Start a LAN match before measuring speed.")

        first_tick = last_tick = read(SIMULATION_TICK, "<I")[0]
        first_job = read(NETWORK_JOB, "<H")[0]
        job = first_job
        stalled = waiting = update_gap = steps = work = 0
        samples = seconds * 10
        start = monotonic()
        for sample in range(1, samples + 1):
            await asyncio.sleep(max(0, start + sample / 10 - monotonic()))
            job, network_wait = read(NETWORK_JOB, "<HB")
            step_work, _, gap, scheduled_steps = read(PACING_STATE, "<4I")
            waiting += bool(network_wait)
            update_gap += gap
            steps += scheduled_steps
            work += step_work
            if sample % 10 == 0:
                tick = read(SIMULATION_TICK, "<I")[0]
                if tick < last_tick:
                    raise ValueError("The match changed during measurement.")
                stalled += tick == last_tick
                last_tick = tick

        elapsed = monotonic() - start
        if settings() != initial:
            raise ValueError("Game mode or speed changed during measurement.")
        return {
            "lanRate": initial[3],
            "ticksPerSecond": round((last_tick - first_tick) / elapsed, 2),
            "networkJobs": (job - first_job) % 65536,
            "stalledSeconds": stalled,
            "seconds": seconds,
            "networkWaitSamples": waiting,
            "samples": samples,
            "meanUpdateGapMs": round(update_gap / samples, 2),
            "meanStepsPerUpdate": round(steps / samples, 2),
            "meanStepWorkMs": round(work / samples, 2),
        }
