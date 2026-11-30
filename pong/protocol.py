# Contributing Authors: Ethan Winston, Dylan Heineman
# Email Addresses:      etwi236@uky.edu, dahe241@uky.edu
# Date:                 11/30/26
# Purpose:              Defines and encodes/decodes wire messages for the client and server.

import json
import math
from typing import Literal, TypedDict, Union


# Protocol-wide constants shared by the server and client.
PROTOCOL_VERSION = 1
SCREEN_WIDTH = 640
SCREEN_HEIGHT = 480
PADDLE_HEIGHT = 50
PADDLE_TOP_MIN = 10
PADDLE_TOP_MAX = SCREEN_HEIGHT - PADDLE_TOP_MIN - PADDLE_HEIGHT


class WelcomeMessage(TypedDict):
    """Initial message assigning a side and communicating the screen dimensions."""

    type: Literal["welcome"]
    protocol_version: int
    player: Literal["left", "right", "spectator"]
    width: int
    height: int


class PaddleUpdate(TypedDict):
    """One player's paddle-only input; the client does not own game state."""

    type: Literal["paddle"]
    sequence: int
    y: float

class RematchVote(TypedDict):
    """One player's rematch vote"""

    type: Literal["rematch"]
    vote: Literal["yes", "no"]

class GameState(TypedDict):
    """Authoritative state snapshot produced by the server."""

    type: Literal["state"]
    sequence: int
    left_paddle_y: float
    right_paddle_y: float
    ball_x: float
    ball_y: float
    ball_vx: float
    ball_vy: float
    left_score: int
    right_score: int


ClientMessage = Union[PaddleUpdate, RematchVote]
ProtocolMessage = Union[WelcomeMessage, PaddleUpdate, RematchVote, GameState]


# Author: Ethan Winston
# Purpose: Create the server's initial player or spectator welcome message.
# Pre: player is "left", "right", or "spectator".
# Post: Returns a welcome message with protocol version and screen dimensions.
def make_welcome(player: Literal["left", "right", "spectator"]) -> WelcomeMessage:
    """Create the initial server message assigning a player and screen size."""
    return {
        "type": "welcome",
        "protocol_version": PROTOCOL_VERSION,
        "player": player,
        "width": SCREEN_WIDTH,
        "height": SCREEN_HEIGHT,
    }


# Author: Ethan Winston
# Purpose: Create a validated client update for one paddle position.
# Pre: sequence is a non-negative integer and y is a finite paddle position.
# Post: Returns a PaddleUpdate; raises ValueError when either value is invalid.
def make_paddle_update(sequence: int, y: Union[int, float]) -> PaddleUpdate:
    """Create a client input containing only its paddle's top-edge y position."""
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
        raise ValueError("sequence must be a non-negative integer")
    if isinstance(y, bool) or not isinstance(y, (int, float)) or not math.isfinite(y):
        raise ValueError("paddle y must be a finite number")
    if not PADDLE_TOP_MIN <= y <= PADDLE_TOP_MAX:
        raise ValueError(
            f"paddle y must be between {PADDLE_TOP_MIN} and {PADDLE_TOP_MAX}"
        )
    return {"type": "paddle", "sequence": sequence, "y": float(y)}

# Author:   Dylan Heineman
# Purpose:  Creates a client input containing its rematch vote
# Pre:      vote is "yes" or "no"
# Post:     Returns a RematchVote with the type "rematch" and the supplied vote;
#           raises ValueError if vote is invalid.
def make_rematch_vote(vote: Literal["yes", "no"]) -> RematchVote:
    if vote not in ("yes", "no"):
        raise ValueError("rematch vote must be 'yes' or 'no'")
    return {"type": "rematch", "vote": vote}


# Author: Ethan Winston
# Purpose: Serialize a protocol message into a newline-delimited JSON frame.
# Pre: message is a JSON-serializable protocol message.
# Post: Returns the UTF-8 encoded message terminated by a newline.
def encode_message(message: ProtocolMessage) -> bytes:
    """Encode one protocol message as a newline-delimited UTF-8 JSON frame."""
    return json.dumps(message, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"


# Author: Ethan Winston
# Purpose: Decode and validate one complete client paddle-update frame.
# Pre: line contains a newline-terminated UTF-8 JSON frame.
# Post: Returns a validated PaddleUpdate; raises ValueError for invalid input.
def decode_paddle_update(line: bytes) -> PaddleUpdate:
    """Decode and validate one complete client paddle-update frame."""
    if not line.endswith(b"\n"):
        raise ValueError("message must end with a newline")

    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("message must be valid UTF-8 JSON") from error

    if not isinstance(message, dict) or set(message) != {"type", "sequence", "y"}:
        raise ValueError("paddle update must contain only type, sequence, and y")
    if message["type"] != "paddle":
        raise ValueError("message type must be 'paddle'")
    return make_paddle_update(message["sequence"], message["y"])

# Author:   Dylan Heineman
# Purpose:  Decodes and validates one complete client rematch vote frame
# Pre:      line is a bytes object containing a newline-terminated message.
# Post:     Returns a validated RematchVote if the frame is valid;
#           raises ValueError otherwise
def decode_rematch_vote(line: bytes) -> RematchVote:
    if not line.endswith(b"\n"):
        raise ValueError("message must end with a newline")

    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("message must be valid UTF-8 JSON") from error

    if not isinstance(message, dict) or set(message) != {"type", "vote"}:
        raise ValueError("rematch vote must contain only type and vote")
    if message["type"] != "rematch":
        raise ValueError("message type must be 'rematch'")
    return make_rematch_vote(message["vote"])

# Author:   Dylan Heineman
# Purpose:  Decodes and validates one complete client message frame;
#           determines type and calls the appropriate sub-decoder
# Pre:      line is a bytes object containing a newline-terminated message.
# Post:     Returns a validated PaddleUpdate or RematchVote based on its type;
#           raises ValueError if the frame is misformatted or has an
#           unsupported type.
def decode_client_message(line: bytes) -> ClientMessage:
    if not line.endswith(b"\n"):
        raise ValueError("message must end with a newline")

    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("message must be valid UTF-8 JSON") from error

    if not isinstance(message, dict) or "type" not in message:
        raise ValueError("message must be a JSON object with a 'type' field")

    if message["type"] == "paddle":
        return decode_paddle_update(line)
    elif message["type"] == "rematch":
        return decode_rematch_vote(line)
    else:
        raise ValueError(f"unknown message type: {message['type']}")