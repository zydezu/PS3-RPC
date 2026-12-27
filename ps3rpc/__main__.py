import contextlib
import io
import signal
from time import sleep, time

try:
    from pypresence import InvalidID, InvalidPipe, ResponseTimeout, ServerError
except ImportError:  # chat-only installs don't need the Discord library
    class InvalidPipe(Exception):
        pass

    class InvalidID(Exception):
        pass

    class ResponseTimeout(Exception):
        pass

    class ServerError(Exception):
        pass

from ps3rpc.chat_rpc import ChatRPCError
from ps3rpc.config import _THERMAL_RE, SEPARATOR, PrepWork
from ps3rpc.scraper import GatherDetails
from ps3rpc.ui import C, clear, err, warn

_EVENT_MARKERS = ("✓", "✗", "⚠")


def _print_header(config_path):
    print(f"{C.BOLD}{C.CYAN}PS3-RPC{C.RESET}  {C.GRAY}(Ctrl+C to stop){C.RESET}")
    print(f"{C.GRAY}Your settings can be found at {config_path}{C.RESET}\n")


def _print_gather_output(captured):
    """Split a chunk of captured scraper output into one-off events"""
    lines = [line for line in captured.splitlines() if line.strip()]
    transient = [line for line in lines if any(m in line for m in _EVENT_MARKERS)]
    steady = [line for line in lines if line not in transient]

    if transient:
        for line in transient:
            print(line)
        print(f"{C.GRAY}{SEPARATOR.rstrip()}{C.RESET}")
    for line in steady:
        print(line)


def main():
    prepWork = PrepWork()
    try:
        prepWork.read_config()
    except KeyboardInterrupt:
        print()
        warn("Setup cancelled — nothing was saved. Exiting.")
        return

    if not str(prepWork.config.get("ip") or "").strip():
        print()
        err("No reachable PS3 was configured, so PS3-RPC can't start.")
        print(
            f"{C.GRAY}Re-run once your PS3 is on with webMAN MOD running, or edit "
            f'the "ip" value in {prepWork.config_path} directly.{C.RESET}'
        )
        return

    # A service manager stop (SIGTERM) should clear the status too.
    def stop(signum, frame):
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGHUP"):
        sig = getattr(signal, name, None)
        if sig is not None:
            signal.signal(sig, stop)

    try:
        prepWork.connect_rpc()
        gatherDetails = GatherDetails(prepWork)
        timer = int(time()) if prepWork.config["show_timer"] else None
        run_loop(prepWork, gatherDetails, timer)
    except KeyboardInterrupt:
        print(f"\n{C.GRAY}Shutting down PS3-RPC.{C.RESET}")
        if prepWork.RPC is not None:
            try:
                prepWork.RPC.clear()
                prepWork.RPC.close()
            except Exception:
                pass


def run_loop(prepWork, gatherDetails, timer):
    closed = False
    show_timer = prepWork.config["show_timer"]
    accurate_timer = prepWork.config["accurate_timer"]
    prev_game = None
    while True:
        # this is slow!
        html_ok = gatherDetails.get_html()

        if not html_ok:
            clear()
            _print_header(prepWork.config_path)
            if gatherDetails.isRetroGame:
                print(
                    f"{C.GRAY}PS2 game previously mounted, keeping RPC active and "
                    f"waiting {prepWork.config['wait_seconds']} seconds{C.RESET}"
                )
                sleep(prepWork.config["wait_seconds"])
            else:
                warn(
                    f"PS3 not found on network, closing RPC and hibernating "
                    f"{prepWork.config['hibernate_seconds']} seconds."
                )
                with contextlib.suppress(
                    ResponseTimeout, InvalidPipe, ChatRPCError, RuntimeError
                ):
                    if not closed:
                        prepWork.RPC.clear()
                    prepWork.RPC.close()
                closed = True
                sleep(float(prepWork.config["hibernate_seconds"]))
        else:
            if closed:
                prepWork.connect_rpc()
                timer = int(time()) if show_timer else None
                prev_game = None
                closed = False

            gather_buf = io.StringIO()
            with contextlib.redirect_stdout(gather_buf):
                if prepWork.config["show_tooltip"]:
                    gatherDetails.get_thermals()
                if prepWork.config["show_tooltip"] and prepWork.config["show_firmware"]:
                    gatherDetails.get_firmware()

                gatherDetails.decide_game_type()
            gathered_output = gather_buf.getvalue()

            if gatherDetails.name:
                gatherDetails.name = _THERMAL_RE.sub("", gatherDetails.name)

            if show_timer:
                game = gatherDetails.titleID or gatherDetails.name
                if game != prev_game:
                    timer = int(time())
                    if accurate_timer and gatherDetails.isInGame:
                        session_seconds = gatherDetails.get_session_seconds()
                        if session_seconds is not None:
                            timer = int(time()) - session_seconds
                    prev_game = game

            clear()
            _print_header(prepWork.config_path)
            _print_gather_output(gathered_output)

            if prepWork.config["show_only_in_game"] and not gatherDetails.isInGame:
                # Clear any stale activity Discord is still showing
                with contextlib.suppress(
                    InvalidPipe, InvalidID, ResponseTimeout, ChatRPCError, RuntimeError
                ):
                    prepWork.RPC.clear()
                print(
                    f"{C.GRAY}On XMB, skipping RPC update (show_only_in_game){C.RESET}"
                )
                sleep(prepWork.config["wait_seconds"])
                continue

            console = (
                "PS3"
                if prepWork.config["short_console_name"]
                else "PlayStation®3 system"
            )
            if gatherDetails.isRetroGame:
                playing_on = f"Playing PS1/2 on {console}"
            elif gatherDetails.isInGame:
                playing_on = f"Playing on {console}"
            else:
                playing_on = f"On {console} XMB"

            show_tooltip = prepWork.config["show_tooltip"]
            as_status_line = show_tooltip and prepWork.config["tooltip_as_status_line"]
            tooltip_text = gatherDetails.build_tooltip() if show_tooltip else None
            # titleID is only a fallback for large_text when tooltip_game_id allows it
            # (or the tooltip feature is off entirely, in which case it doesn't apply).
            game_id_text = (
                gatherDetails.titleID
                if not show_tooltip or prepWork.config["tooltip_game_id"]
                else None
            )
            large_text = (
                game_id_text if as_status_line else tooltip_text or game_id_text
            )
            status_extra = tooltip_text if as_status_line else None

            rpc_kwargs = {
                "large_image": gatherDetails.image,
                "large_text": large_text,
                "start": timer,
            }
            if prepWork.config["use_appname"]:
                rpc_kwargs["details"] = gatherDetails.name
                rpc_kwargs["state"] = status_extra or playing_on
            else:
                rpc_kwargs["name"] = gatherDetails.name
                rpc_kwargs["details"] = status_extra
                rpc_kwargs["state"] = playing_on

            try:
                prepWork.RPC.update(**rpc_kwargs)
            except (InvalidPipe, InvalidID):
                prepWork.RPC.close()
                prepWork.connect_rpc()
            except (ServerError, ChatRPCError) as e:
                err(f"Could not publish the RPC update: {e}")
                if prepWork.publisher() == "discord":
                    print(
                        f"{C.GRAY}If you have more than one instance of PS3-RPC "
                        f"running, please close the others.{C.RESET}"
                    )

            sleep(prepWork.config["wait_seconds"])


if __name__ == "__main__":
    main()
