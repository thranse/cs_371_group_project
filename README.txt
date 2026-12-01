Pong Online - CS 371 Fall 2026
==============================

Project
-------
This project is a networked Pong game. Two players connect to a TCP server and play
against each other. The server owns the game state, advances the ball, handles collisions
and scoring, and broadcasts state updates to the clients. Additional clients can join as
read-only spectators.

Group Members and Contact
-------------------------
Isaac Kleinjan - ikl223@uky.edu
Ethan Winston - etwi236@uky.edu
Dylan Heineman - dahe241@uky.edu

GitHub: https://github.com/thranse/cs_371_group_project

Project Files
-------------
 pong/pongClient.py       Tkinter connection screen and Pygame player/spectator client
 pong/pongServer.py       TCP server, game loop, physics, scoring, spectators, and rematches
 pong/protocol.py         Shared message formats, validation, and JSON framing
 pong/assets/             Fonts, images, and sound effects
 requirements.txt         Python package dependencies

Requirements and Installation
------------------------------
Use Python 3.9 or newer. From the project root, install the required package with:

    python -m pip install -r requirements.txt

The project uses Pygame for graphics and audio. Networking, threading, JSON, and the
Tkinter connection screen use Python's standard library.

Running a Game
--------------
1. On the host computer, open a terminal in the project root and start the server:

       python pong/pongServer.py

   The server listens on all network interfaces at TCP port 12345 and waits for two
   players. Allow inbound TCP traffic on port 12345 in the host computer's firewall if
   required.

2. On each of the two player computers, open a terminal in the `pong` directory and run:

       python pongClient.py

3. In the client window, enter the host computer's reachable IP address and port
   `12345`, then select Join. Use the host's LAN address for a local network game or its
   VPN address when connecting over a VPN. Do not enter `0.0.0.0` as the client address.

4. The first player to connect is assigned the left paddle; the second is assigned the
   right paddle. The server sends neither welcome message nor game state until both
   players are connected. Connections made after the two players join are read-only
   spectators.

Gameplay
--------
- Use the Up and Down arrow keys to move your paddle.
- The first player to score five points wins.
- After a game ends, each player can press `y` to vote for a rematch or `n` to end the
  session. A rematch starts only if both players vote yes; a no vote from either player
  ends the session.
- Spectators can watch the game but cannot control paddles or vote.
- After a session ends, restart the server before starting another game.

Networking Protocol
-------------------
The client and server exchange newline-delimited UTF-8 JSON messages over TCP. The
protocol is defined in `pong/protocol.py`. Clients send only their own paddle position and
an increasing input sequence number. They may also send a yes/no rematch vote after a
game ends. The server validates client messages and sends snapshots containing both
paddle positions, ball position and velocity, score, and a server sequence number.
Snapshots are broadcast to both players and all connected spectators at a target rate of
60 updates per second.

Testing
-------
From the project root, run the automated tests with:

    python -m unittest discover -s pong -p "test_*.py"

The tests cover protocol message validation, player startup and assignment, spectator
connections, state broadcasts, game physics, collisions, and scoring.

Scope and Limitations
---------------------
The server supports one game session with two active players and additional spectators.
The session ends if a player disconnects or either player votes no after a game. The
project does not include player registration or authentication, encrypted communication,
or a web leaderboard.