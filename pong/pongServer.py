# =================================================================================================
# Contributing Authors:     Ethan Winston, Dylan Heineman
# Email Addresses:          etwi236@uky.edu, dahe241@uky.edu
# Date:                     11/30/26
# Purpose:                  Run the authoritative Pong server for two players and spectators.
# Misc:                     Handles paddle input, game physics, rematch votes, and state broadcasts.
# =================================================================================================

from __future__ import annotations

import socket
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ContextManager, Literal, Sequence, TypedDict, Optional

# Import protocol types only during static checking; production imports are below.
if TYPE_CHECKING:
    from .protocol import GameState, PaddleUpdate, RematchVote, ProtocolMessage

if __package__:
    from .protocol import (
        PADDLE_HEIGHT,
        SCREEN_HEIGHT,
        SCREEN_WIDTH,
        decode_client_message,
        encode_message,
        make_welcome,
    )
else:
    from protocol import (
        PADDLE_HEIGHT,
        SCREEN_HEIGHT,
        SCREEN_WIDTH,
        decode_client_message,
        encode_message,
        make_welcome,
    )


# Network listener configuration.
HOST = "0.0.0.0"
PORT = 12345
PLAYER_SIDES: tuple[Literal["left", "right"], ...] = ("left", "right")
MAX_MESSAGE_BYTES = 4096

# Server-side game geometry and update settings.
BALL_SIZE = 5
PADDLE_WIDTH = 10
WALL_THICKNESS = 10
WINNING_SCORE = 5
TICK_RATE = 60
TICK_INTERVAL = 1 / TICK_RATE


@dataclass
class ServerGameState:
    """State the server shares between the two connected players."""

    # Paddle y coordinates are the top edges of each paddle.
    left_paddle_y: float = (SCREEN_HEIGHT / 2) - (PADDLE_HEIGHT / 2)
    right_paddle_y: float = (SCREEN_HEIGHT / 2) - (PADDLE_HEIGHT / 2)
    ball_x: float = SCREEN_WIDTH / 2
    ball_y: float = SCREEN_HEIGHT / 2
    ball_vx: float = -5.0
    ball_vy: float = 0.0
    left_score: int = 0
    right_score: int = 0

    # Every snapshot and accepted input has a monotonically ordered sequence.
    sequence: int = 0
    last_input_sequence: dict[Literal["left", "right"], int] = field(
        default_factory=lambda: {"left": -1, "right": -1}
    )

    # Track votes for restarting the game (Dylan)
    rematch_votes: dict[Literal["left", "right"], Optional[Literal["yes", "no"]]] = field(
        default_factory=lambda: {"left": None, "right": None}
    )

    # Track connected spectators so the server can broadcast state to them as well. (Dylan)
    spectators: list[socket.socket] = field(default_factory=list)

    # The lock protects state shared by the network handlers and game loop.
    lock: ContextManager[bool] = field(default_factory=threading.Lock)
    stopped: threading.Event = field(default_factory=threading.Event)


class PlayerClient(TypedDict):
    """A connected socket paired with the side assigned by the server."""

    side: Literal["left", "right"]
    socket: socket.socket

# Author: Ethan Winston
# Purpose: Send one protocol message to a connected socket.
# Pre: The client socket is connected and the message follows the protocol.
# Post: The encoded message is sent as one newline-terminated JSON frame.
def send_message(client: socket.socket, message: ProtocolMessage) -> None:
    """Send one newline-delimited JSON message to a connected client."""
    client.sendall(encode_message(message))


# Author: Ethan Winston
# Purpose: Copy the current game fields into a protocol state message.
# Pre: The caller holds the state lock.
# Post: Returns a snapshot of the current state without modifying it.
def make_state_snapshot(state: ServerGameState) -> GameState:
    """Build the full state message while the caller holds the state lock."""
    return {
        "type": "state",
        "sequence": state.sequence,
        "left_paddle_y": state.left_paddle_y,
        "right_paddle_y": state.right_paddle_y,
        "ball_x": state.ball_x,
        "ball_y": state.ball_y,
        "ball_vx": state.ball_vx,
        "ball_vy": state.ball_vy,
        "left_score": state.left_score,
        "right_score": state.right_score,
    }


# Author: Ethan Winston and Dylan Heineman
# Purpose: Send one consistent state snapshot to players and connected spectators.
# Pre: Both player sockets are connected; the state lock can be acquired.
# Post: The snapshot is sent to active clients and disconnected spectators are removed.
def broadcast_state(
    clients: tuple[PlayerClient, PlayerClient], state: ServerGameState
) -> None:
    """Send the same consistent server snapshot to each connected player and spectator."""
    # Lock once so both frames are created from the exact same game-state values.
    with state.lock:
        message = make_state_snapshot(state)
        frame = encode_message(message)

        # Broadcast to the active players
        for player in clients:
            player["socket"].sendall(frame)

        # Broadcast to the spectators; remove any that have disconnected.
        disconnected_spectators = []
        for spec_sock in state.spectators:
            try:
                spec_sock.sendall(frame)
            except OSError:
                disconnected_spectators.append(spec_sock)
                
        for spec_sock in disconnected_spectators:
            state.spectators.remove(spec_sock)
            spec_sock.close()


# Author: Ethan Winston
# Purpose: Apply a validated paddle position from its assigned player.
# Pre: The update has a valid position and a sequence newer than that player's last input.
# Post: The player's paddle position and last accepted input sequence are updated.
def apply_paddle_update(
    state: ServerGameState,
    side: Literal["left", "right"],
    update: PaddleUpdate,
) -> None:
    """Apply a newer client input to that player's paddle."""
    with state.lock:
        # Reject stale or repeated sequences so delayed packets cannot overwrite
        # newer paddle input.
        if update["sequence"] <= state.last_input_sequence[side]:
            raise ValueError("paddle sequence must increase for each player")

        if side == "left":
            state.left_paddle_y = update["y"]
        else:
            state.right_paddle_y = update["y"]
        state.last_input_sequence[side] = update["sequence"]


# Author: Dylan Heineman
# Purpose: Record a player's rematch vote and restart or stop the session as appropriate.
# Pre: The vote is valid and the game state and player side are initialized.
# Post: Votes are recorded only after game over; unanimous yes resets the game, while no stops it.
def apply_rematch_vote(
        clients: tuple[PlayerClient, PlayerClient],
        state: ServerGameState,
        side: Literal["left", "right"],
        vote: RematchVote,
) -> None:
    """Record rematch votes from each player and act on them"""
    with state.lock:
        # Only allow votes if the game is over
        if max(state.left_score, state.right_score) >= WINNING_SCORE:
            state.rematch_votes[side] = vote["vote"]

            # Reset and restart the game if both clients responded "yes"
            if all(choice == "yes" for choice in state.rematch_votes.values()):
                state.left_score = 0
                state.right_score = 0
                state.left_paddle_y = (SCREEN_HEIGHT - PADDLE_HEIGHT) / 2
                state.right_paddle_y = (SCREEN_HEIGHT - PADDLE_HEIGHT) / 2
                reset_ball(state, direction=-1)
                state.rematch_votes = {"left": None, "right": None}
            elif any(choice == "no" for choice in state.rematch_votes.values()):
                stop_session(clients, state);


# Author: Ethan Winston
# Purpose: Advance ball physics, collisions, and scoring by one server tick.
# Pre: The game state has been initialized with valid coordinates, velocities, and scores.
# Post: Ball, velocity, score, and snapshot sequence reflect one tick of play.
def step_game_state(state: ServerGameState) -> None:
    """Advance the authoritative ball and scoring state by one server tick."""
    with state.lock:
        state.sequence += 1

        # Stop the ball after the first player reaches the winning score.
        if max(state.left_score, state.right_score) >= WINNING_SCORE:
            return

        state.ball_x += state.ball_vx
        state.ball_y += state.ball_vy

        # Keep the ball inside the top and bottom walls.
        if state.ball_y <= WALL_THICKNESS and state.ball_vy < 0:
            state.ball_y = float(WALL_THICKNESS)
            state.ball_vy *= -1
        elif (
            state.ball_y + BALL_SIZE >= SCREEN_HEIGHT - WALL_THICKNESS
            and state.ball_vy > 0
        ):
            state.ball_y = float(SCREEN_HEIGHT - WALL_THICKNESS - BALL_SIZE)
            state.ball_vy *= -1

        left_paddle_x = WALL_THICKNESS
        right_paddle_x = SCREEN_WIDTH - WALL_THICKNESS - PADDLE_WIDTH
        ball_right = state.ball_x + BALL_SIZE
        ball_bottom = state.ball_y + BALL_SIZE

        # Detect a moving ball entering the left paddle's collision rectangle.
        if (
            state.ball_vx < 0
            and state.ball_x <= left_paddle_x + PADDLE_WIDTH
            and ball_right >= left_paddle_x
            and ball_bottom > state.left_paddle_y
            and state.ball_y < state.left_paddle_y + PADDLE_HEIGHT
        ):
            state.ball_x = float(left_paddle_x + PADDLE_WIDTH)
            state.ball_vx = abs(state.ball_vx)
            state.ball_vy = float(
                (int(state.ball_y) + BALL_SIZE // 2
                 - (int(state.left_paddle_y) + PADDLE_HEIGHT // 2)) // 2
            )

        # Detect a moving ball entering the right paddle's collision rectangle.
        elif (
            state.ball_vx > 0
            and ball_right >= right_paddle_x
            and state.ball_x <= right_paddle_x + PADDLE_WIDTH
            and ball_bottom > state.right_paddle_y
            and state.ball_y < state.right_paddle_y + PADDLE_HEIGHT
        ):
            state.ball_x = float(right_paddle_x - BALL_SIZE)
            state.ball_vx = -abs(state.ball_vx)
            state.ball_vy = float(
                (int(state.ball_y) + BALL_SIZE // 2
                 - (int(state.right_paddle_y) + PADDLE_HEIGHT // 2)) // 2
            )

        # Crossing either side awards the opposite player a point.
        if state.ball_x > SCREEN_WIDTH:
            state.left_score += 1
            reset_ball(state, direction=-1)
        elif state.ball_x < 0:
            state.right_score += 1
            reset_ball(state, direction=1)


# Author: Ethan Winston
# Purpose: Reset the ball to center and set its horizontal direction.
# Pre: Direction is -1 toward the left or 1 toward the right.
# Post: Ball position is centered, horizontal velocity matches direction, and vertical velocity is zero.
def reset_ball(state: ServerGameState, direction: Literal[-1, 1]) -> None:
    """Place the ball at center after a point and set its horizontal direction."""
    state.ball_x = SCREEN_WIDTH / 2
    state.ball_y = SCREEN_HEIGHT / 2
    state.ball_vx = float(5 * direction)
    state.ball_vy = 0.0


# Author: Ethan Winston and Dylan Heineman
# Purpose: Receive, validate, and apply messages from one player.
# Pre: Player and peer sockets are connected and assigned to a running session.
# Post: Valid inputs update state; disconnects or invalid input stop the session.
def handle_client(
    player: PlayerClient,
    clients: tuple[PlayerClient, PlayerClient],
    state: ServerGameState,
) -> None:
    """Read, validate, and apply newline-delimited paddle updates from a player."""
    # TCP does not preserve message boundaries, so retain incomplete bytes
    # between recv() calls and process only complete newline-terminated frames.
    pending = bytearray()
    try:
        while not state.stopped.is_set():
            chunk = player["socket"].recv(4096)
            if not chunk:
                break
            pending.extend(chunk)
            while b"\n" in pending:
                line, _, remainder = pending.partition(b"\n")
                pending = bytearray(remainder)
                frame = line + b"\n"

                # Limit both complete frames and partial unframed payloads.
                if len(frame) > MAX_MESSAGE_BYTES:
                    raise ValueError("client message exceeds the maximum frame size")
                # Decode the client message and apply based on type
                message = decode_client_message(frame)
                if message["type"] == "paddle":
                    apply_paddle_update(state, player["side"], message)
                elif message["type"] == "rematch":
                    apply_rematch_vote(clients, state, player["side"], message)
            if len(pending) >= MAX_MESSAGE_BYTES:
                raise ValueError("client message exceeds the maximum frame size")
    except OSError as error:
        if not state.stopped.is_set():
            print(f"{player['side']} client connection closed: {error}")
    except ValueError as error:
        print(f"Invalid message from {player['side']} client: {error}")
    finally:
        stop_session(clients, state)


# Author: Ethan Winston
# Purpose: Mark the game session stopped and unblock player socket readers.
# Pre: The client collection and session state have been initialized.
# Post: The stopped event is set and each player socket is shut down.
def stop_session(
    clients: Sequence[PlayerClient], state: ServerGameState
) -> None:
    """Stop the two-player session and unblock the other client's reader."""
    if state.stopped.is_set():
        return
    state.stopped.set()
    for player in clients:
        try:
            player["socket"].shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


# Author: Ethan Winston
# Purpose: Advance and broadcast game state at the configured tick rate.
# Pre: Both player clients are connected and the session is not stopped.
# Post: State snapshots are broadcast until the session stops or a send fails.
def run_game_loop(
    clients: tuple[PlayerClient, PlayerClient], state: ServerGameState
) -> None:
    """Advance and broadcast authoritative game state at a fixed update rate."""
    # Maintain a target schedule rather than adding a sleep after each full tick.
    next_tick = time.monotonic()
    while not state.stopped.is_set():
        next_tick += TICK_INTERVAL
        step_game_state(state)
        try:
            broadcast_state(clients, state)
        except OSError as error:
            print(f"Client connection closed while broadcasting game state: {error}")
            stop_session(clients, state)
            return

        delay = next_tick - time.monotonic()
        if delay > 0:
            state.stopped.wait(delay)
        else:
            next_tick = time.monotonic()

# Author: Ethan Winston and Dylan Heineman
# Purpose: Accept players and spectators, then manage the shared game session.
# Pre: The listening socket is bound and listening for TCP connections.
# Post: The session runs until stopped; accepted sockets and worker threads are cleaned up.
def serve_clients(server_socket: socket.socket) -> None:
    """Accept two clients and run their server-authoritative Pong session."""
    clients: list[PlayerClient] = []
    handlers: list[threading.Thread] = []
    state = ServerGameState()
    try:
        # Assign sides in connection order: the first client is left.
        for player, side in enumerate(PLAYER_SIDES, start=1):
            connection, address = server_socket.accept()
            client: PlayerClient = {"side": side, "socket": connection}
            clients.append(client)
            print(f"Player {player} connected from {address}")

        # Introduce both players before starting the shared simulation.
        for client in clients:
            send_message(
                client["socket"],
                make_welcome(client["side"]),
            )

        client_pair = (clients[0], clients[1])
        broadcast_state(client_pair, state)

        # Each client reader updates shared state while the main thread ticks physics.
        handlers = [
            threading.Thread(
                target=handle_client,
                args=(client, client_pair, state),
                daemon=True,
            )
            for client in client_pair
        ]
        for handler in handlers:
            handler.start()

        # Spawn a background thread for the game loop so the main thread can accept spectators.
        game_thread = threading.Thread(
            target=run_game_loop,
            args=(client_pair, state),
            daemon=True
        )
        game_thread.start()
        handlers.append(game_thread)

        # Keep the main thread alive to accept spectators
        server_socket.settimeout(1.0)
        while not state.stopped.is_set():
            try:
                connection, address = server_socket.accept()
                send_message(connection, make_welcome("spectator"))
                with state.lock:
                    state.spectators.append(connection)
            except socket.timeout:
                continue
    finally:
        # Stop network activity, join handlers, and close every accepted socket.
        stop_session(clients, state)
        for handler in handlers:
            handler.join(timeout=1)
        for client in clients:
            client["socket"].close()
        for spectator in state.spectators:
            spectator.close()


# Author: Ethan Winston
# Purpose: Bind the configured server address and begin accepting game connections.
# Pre: The configured host and port are available for binding.
# Post: The server accepts and serves one game session.
def main() -> None:
    """Start the two-client connectivity server."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_socket:
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((HOST, PORT))
        server_socket.listen(2)
        print(f"Waiting for clients on {HOST}:{PORT}")
        serve_clients(server_socket)


if __name__ == "__main__":
    main()
