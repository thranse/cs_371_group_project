Contact Info
============

Group Members & Email Addresses:

    Isaac Kleinjan, ikl223@uky.edu
    Person 1, person1@uky.edu
    Dylan Heineman, dahe241@uky.edu

Versioning
==========

Github Link: https://github.com/thranse/cs_371_group_project

General Info
============
The current server milestone checks that two TCP clients can connect, receive player-side
assignments, and play a server-authoritative game. The server validates paddle updates,
advances the ball, handles collisions and scoring, and broadcasts shared snapshots at 60
updates per second.

Protocol Contract
=================
The protocol is defined in `pong/protocol.py`. Messages are UTF-8 JSON objects, one per
newline-terminated frame. TCP may split or combine frames, so the receiving side must
buffer bytes until it has a complete line.

The server owns the game state: player paddle positions, ball position and velocity, and
both scores. A client sends only its own paddle's top-edge y coordinate and a per-client,
non-negative input sequence number:

`{"type":"paddle","sequence":7,"y":215.0}`

The server sends both clients an initial state snapshot and then a snapshot for each
server tick. The snapshot sequence increases each tick:

`{"type":"state","sequence":42,"left_paddle_y":215.0,"right_paddle_y":200.0,"ball_x":320.0,"ball_y":240.0,"ball_vx":-5.0,"ball_vy":0.0,"left_score":1,"right_score":0}`

On connection, the server sends a welcome frame containing protocol version, assigned
side (`left` or `right`), and screen dimensions. It accepts only increasing paddle input
sequences. The ball bounces from the walls and paddles; a missed ball awards a point and
resets it toward the player who scored. The first player to five points wins, after which
the server freezes the ball. The client applies the ball, score, and paddle values in
each state snapshot to render the authoritative game; the client runs no ball or score
simulation of its own.

Client Implementation
=====================

The client (`pongClient.py`) uses pygame for the game window and tkinter for the start
screen. It connects to the server over TCP, sends only this player's paddle position, and
draws the paddles, ball, and score from the server's state snapshots.

Joining: The start screen takes the server's IP address and port. Pressing Join opens a
TCP connection (connection errors are shown on the screen) and waits for the server's
welcome frame, which arrives once both players have connected. The welcome gives this
player's side (`left` or `right`) and the screen size, which are passed to the game
loop.

Reading messages: TCP is a byte stream, so one `recv()` can return part of a message or
several at once. The client keeps a buffer of received bytes, splits it on the `\n` that
ends each message, and parses each complete line as JSON. `read_line` does this
(blocking) for the welcome frame, and the game loop does the same without blocking. Any
bytes left over after the welcome are passed into the game loop so no messages are lost.

Game loop: After the welcome, the socket is set to non-blocking so `recv()` returns
immediately when the server has nothing to send, instead of freezing the window. Each
frame (60 per second) the client:
    1. Reads key presses and moves its own paddle.
    2. While a key is held, sends a paddle message with the paddle's y position and a
       sequence number. The number starts at 0 and increases by 1 after each successful
       send, because the server rejects any update whose number is not higher than the
       last one it received from that player.
    3. Reads any state snapshots from the server. From each one it takes the opponent's
       paddle position, the ball position, and both scores. The snapshot also holds this
       player's own paddle position, which is ignored because the client already knows
       it.
    4. Draws the paddles, ball, center line, and score. When either score reaches five,
       the win message is shown instead of the ball.

Server authority: The client runs no ball physics or scoring. The server decides all
bounces and points, so both windows always show the same game. The protocol also
requires this, since the server rejects client messages that contain ball or score
fields. The client only plays sounds: a point sound when the total score goes up,
and a bounce sound when the ball's velocity changes direction.

Error handling: If the connection fails, closes, or resets, the game loop ends and the
socket is closed. The client sends only the fields the server accepts, because the
server ends the session when it receives an invalid message.

Display fix: The starter code refreshed only a list of rectangles each frame, which left
afterimages of old paddle and ball positions. The client now redraws the whole window
each frame with `pygame.display.flip()`.

Install Instructions
====================

Run the following line to install the required libraries for this project:

`pip3 install -r requirements.txt`

Connectivity Test
=================
From the project root, run:

`python -m unittest discover -s pong -p "test_*.py"`

Start the server with:

`python pong/pongServer.py`

Connect two clients to the server computer's reachable IP address on port 12345. The
first client receives the `left` assignment and the second receives `right`. Each client
sends newline-delimited paddle updates; the server runs the game and sends state snapshots
to both players. The automated tests exercise both the production server and the game
physics.

To start a client, run `python pongClient.py` from the `pong` folder, then enter the
server's IP address (its VPN address, if playing over a VPN) and port in the Join window.