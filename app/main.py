import asyncio
from base64 import b64decode
from binascii import Error as Base64Error
from contextlib import asynccontextmanager, suppress
from hmac import compare_digest
from json import JSONDecodeError
from os import environ, killpg
from pathlib import Path
from secrets import token_hex, token_urlsafe
from signal import SIGKILL, SIGTERM
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocketDisconnect

from .lan import measure_match, prepare_host_game, supports_computer_lords

GAME = Path("/game/Stronghold2.exe")
LOG = Path("/state/game.log")
AUTH_ENABLED = environ.get("MANAGER_AUTH", "basic") != "disabled"
PASSWORD = environ.get("ADMIN_PASSWORD", "")
DESKTOP_COOKIE = "sh2_desktop"


class GameSession:
    def __init__(self):
        self.process = None
        self.lock = asyncio.Lock()
        self.game_directory = None
        self.computer_lords = False
        self.lan_tools_available = supports_computer_lords(GAME)
        self.measuring = False

    def status(self):
        logs = ""
        with suppress(FileNotFoundError), LOG.open("rb") as stream:
            stream.seek(max(0, LOG.stat().st_size - 16384))
            logs = stream.read(16384).decode(errors="replace")
        return {
            "filesReady": GAME.is_file(),
            "running": self.process is not None and self.process.returncode is None,
            "exitCode": self.process.returncode if self.process else None,
            "logs": logs,
            "computerLords": self.computer_lords,
            "lanToolsAvailable": self.lan_tools_available,
            "measuring": self.measuring,
        }

    async def start(self, computer_lords):
        if self.process is not None and self.process.returncode is None:
            return
        if not GAME.is_file():
            raise FileNotFoundError(f"Place the installed game files in {GAME.parent}.")
        await self.stop()
        game = GAME
        try:
            if computer_lords:
                self.game_directory = TemporaryDirectory(prefix="stronghold-game-")
                game = prepare_host_game(GAME, Path(self.game_directory.name))
            with LOG.open("wb") as stream:
                self.process = await asyncio.create_subprocess_exec(
                    "wine", str(game), cwd=game.parent, start_new_session=True,
                    stdout=stream, stderr=asyncio.subprocess.STDOUT,
                )
        except BaseException:
            self.clean_game_directory()
            raise
        self.computer_lords = computer_lords

    async def stop(self):
        if self.process is not None:
            await terminate(self.process)
            wine_stop = await asyncio.create_subprocess_exec("wineserver", "-k")
            await wine_stop.wait()
            self.process = None
        self.clean_game_directory()

    def clean_game_directory(self):
        if self.game_directory is not None:
            self.game_directory.cleanup()
            self.game_directory = None


async def terminate(process):
    if process.returncode is not None:
        return
    with suppress(ProcessLookupError):
        killpg(process.pid, SIGTERM)
    try:
        await asyncio.wait_for(process.wait(), timeout=4)
    except TimeoutError:
        with suppress(ProcessLookupError):
            killpg(process.pid, SIGKILL)
        await process.wait()


@asynccontextmanager
async def lifespan(app):
    if AUTH_ENABLED and len(PASSWORD) < 12:
        raise RuntimeError("ADMIN_PASSWORD needs at least 12 characters.")
    app.state.session = GameSession()
    app.state.desktop_token = token_urlsafe(32)
    with TemporaryDirectory(prefix="stronghold-desktop-") as directory:
        socket_path = str(Path(directory) / "vnc.sock")
        environ["DISPLAY"] = ":98"
        authority = Path(directory) / "Xauthority"
        authority.touch(mode=0o600)
        environ["XAUTHORITY"] = str(authority)
        add_cookie = await asyncio.create_subprocess_exec(
            "xauth", "add", environ["DISPLAY"], ".", token_hex(16),
        )
        if await add_cookie.wait():
            raise RuntimeError("Could not authorize the virtual display.")
        desktop = await asyncio.create_subprocess_exec(
            "Xtigervnc", environ["DISPLAY"], "-geometry", "1280x800", "-depth", "24",
            "-nolisten", "tcp", "-rfbport", "-1", "-rfbunixpath", socket_path,
            "-auth", str(authority), "-SecurityTypes", "None", "+extension", "GLX", "-noreset",
            start_new_session=True,
        )
        window_manager = None
        try:
            for _ in range(100):
                if desktop.returncode is not None:
                    break
                if Path(socket_path).is_socket():
                    break
                await asyncio.sleep(0.1)
            else:
                raise RuntimeError("Virtual desktop did not start.")
            if desktop.returncode is not None:
                raise RuntimeError(f"Virtual desktop exited with code {desktop.returncode}.")
            window_manager = await asyncio.create_subprocess_exec(
                "openbox", start_new_session=True,
            )
            app.state.desktop_socket = socket_path
            yield
        finally:
            try:
                await app.state.session.stop()
            finally:
                if window_manager:
                    await terminate(window_manager)
                await terminate(desktop)


def authorized(request):
    scheme, _, encoded = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        credentials = b64decode(encoded, validate=True)
    except (Base64Error, ValueError):
        return False
    return compare_digest(credentials, ("admin:" + PASSWORD).encode())


async def manager_http(request, call_next):
    if AUTH_ENABLED and not authorized(request):
        return PlainTextResponse(
            "Sign in as admin.", status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="Stronghold 2", charset="UTF-8"'},
        )
    response = await call_next(request)
    if request.url.path == "/desktop/":
        response.set_cookie(
            DESKTOP_COOKIE, request.app.state.desktop_token, path="/desktop/ws",
            httponly=True, samesite="strict", secure=request.url.scheme == "https",
        )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


async def status(request):
    return JSONResponse(request.app.state.session.status())


async def control(request):
    if request.headers.get("x-stronghold-manager") != "1":
        return JSONResponse({"error": "Use the manager dashboard to control the game."}, 403)
    action = request.path_params["action"]
    if action not in {"start", "stop", "restart"}:
        return JSONResponse({"error": "Unknown game action."}, 404)
    session = request.app.state.session
    async with session.lock:
        computer_lords = session.computer_lords
        if action == "start" and await request.body():
            try:
                settings = await request.json()
            except JSONDecodeError:
                settings = None
            if (
                not isinstance(settings, dict)
                or settings.keys() != {"computerLords"}
                or not isinstance(settings["computerLords"], bool)
            ):
                return JSONResponse({"error": "computerLords must be true or false."}, 400)
            computer_lords = settings["computerLords"]
        try:
            if action in {"stop", "restart"}:
                await session.stop()
            if action in {"start", "restart"}:
                await session.start(computer_lords)
        except (OSError, ValueError) as error:
            return JSONResponse({"error": str(error)}, 409)
        return JSONResponse(session.status())


async def measure_speed(request):
    if request.headers.get("x-stronghold-manager") != "1":
        return JSONResponse({"error": "Use the manager dashboard to measure the game."}, 403)
    session = request.app.state.session
    process = session.process
    if not session.lan_tools_available or process is None or process.returncode is not None:
        return JSONResponse({"error": "Start the supported ModernDL build to measure speed."}, 409)
    if session.measuring:
        return JSONResponse({"error": "A speed measurement is already running."}, 409)
    game = Path(session.game_directory.name) / GAME.name if session.game_directory else GAME
    session.measuring = True
    try:
        return JSONResponse(await measure_match(process.pid, game))
    except ValueError as error:
        return JSONResponse({"error": str(error)}, 409)
    except PermissionError:
        return JSONResponse({"error": "The Linux runtime denied access to the game counters."}, 409)
    except OSError:
        return JSONResponse({"error": "The game counters became unavailable during measurement."}, 409)
    finally:
        session.measuring = False


async def desktop_page(request):
    return RedirectResponse(
        "/desktop/vnc_lite.html?path=desktop%2Fws&scale=true",
    )


async def desktop_socket(websocket):
    try:
        origin = urlsplit(websocket.headers.get("origin", ""))
    except ValueError:
        await websocket.close()
        return
    cookie = websocket.cookies.get(DESKTOP_COOKIE, "")
    if (
        origin.scheme not in {"http", "https"}
        or origin.netloc != websocket.headers.get("host")
        or not compare_digest(cookie.encode(), websocket.app.state.desktop_token.encode())
    ):
        await websocket.close()
        return

    try:
        reader, writer = await asyncio.open_unix_connection(websocket.app.state.desktop_socket)
    except OSError:
        await websocket.close()
        return

    async def browser_to_vnc():
        while True:
            writer.write(await websocket.receive_bytes())
            await writer.drain()

    async def vnc_to_browser():
        while data := await reader.read(65536):
            await websocket.send_bytes(data)

    tasks = []
    try:
        await websocket.accept()
        tasks = [asyncio.create_task(relay()) for relay in (browser_to_vnc, vnc_to_browser)]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.close()
        with suppress(OSError):
            await writer.wait_closed()
        with suppress(RuntimeError, OSError, WebSocketDisconnect):
            await websocket.close()


app = Starlette(
    lifespan=lifespan,
    routes=[
        Route("/api/status", status),
        Route("/api/game/{action}", control, methods=["POST"]),
        Route("/api/lan/measure", measure_speed, methods=["POST"]),
        WebSocketRoute("/desktop/ws", desktop_socket),
        Route("/desktop/", desktop_page),
        Mount("/desktop", StaticFiles(directory="/usr/share/novnc")),
        Mount("/", StaticFiles(directory=Path(__file__).with_name("static"), html=True)),
    ],
)
app.middleware("http")(manager_http)

if __name__ == "__main__":
    uvicorn.run(app, host=environ.get("MANAGER_BIND", "127.0.0.1"),
                port=int(environ.get("MANAGER_PORT", "8082")))
