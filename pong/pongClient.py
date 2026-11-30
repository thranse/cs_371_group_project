# =================================================================================================
# Contributing Authors:	    Isaac Kleinjan, Dylan Heineman
# Email Addresses:          ikl223@uky.edu, dahe241@uky.edu
# Date:                     11/29/2026
# Purpose:                  Connects to the server over TCP. Sends this player's paddle position
#                           and draws the paddles, ball, and score from the server's game state.
# =================================================================================================

import pygame
import tkinter as tk
import sys
import socket
import json

from assets.code.helperCode import *

from protocol import encode_message, make_rematch_vote

# Author: Isaac Kleinjan
# Purpose: Reads one complete message 
#          Keeps reading into buf until a "\n" (end of message) is reached
#          Parses everything before it as JSON and returns it with the leftover bytes
# Pre:     client is a connected, blocking socket and buf is a bytes object
# Post:    Returns the parsed JSON object and any leftover bytes
#          Raises ConnectionError if the server closes the connection
def read_line(client, buf):
    while b"\n" not in buf:
        chunk = client.recv(4096)
        if not chunk:
            raise ConnectionError("server closed the connection")
        buf += chunk
    line, _, buf = buf.partition(b"\n")
    return json.loads(line), buf

# Author: Isaac Kleinjan, Dylan Heineman
# Purpose: Runs the game window for a player or spectator
#          Sends paddle updates and rematch votes to the server
#          Draws the paddles, ball, and score from the server's game state
# Pre:     client is a connected TCP socket and the welcome message has been read
#          playerPaddle is "left", "right", or "spectator"
#          buf holds any bytes received after the welcome message
# Post:    Returns when the connection closes or is lost
#          Exits the program if the game window is closed
def playGame(screenWidth:int, screenHeight:int, playerPaddle:str, client:socket.socket, buf:bytes=b"") -> None:
    
    # Pygame inits
    pygame.mixer.pre_init(44100, -16, 2, 2048)
    pygame.init()

    # Constants
    WHITE = (255,255,255)
    clock = pygame.time.Clock()
    scoreFont = pygame.font.Font("./assets/fonts/pong-score.ttf", 32)
    winFont = pygame.font.Font("./assets/fonts/visitor.ttf", 48)
    pointSound = pygame.mixer.Sound("./assets/sounds/point.wav")
    bounceSound = pygame.mixer.Sound("./assets/sounds/bounce.wav")

    # Display objects
    screen = pygame.display.set_mode((screenWidth, screenHeight))
    winMessage = pygame.Rect(0,0,0,0)
    topWall = pygame.Rect(-10,0,screenWidth+20, 10)
    bottomWall = pygame.Rect(-10, screenHeight-10, screenWidth+20, 10)
    centerLine = []
    for i in range(0, screenHeight, 10):
        centerLine.append(pygame.Rect((screenWidth/2)-5,i,5,5))

    # Paddle properties and init
    paddleHeight = 50
    paddleWidth = 10
    paddleStartPosY = (screenHeight/2)-(paddleHeight/2)
    leftPaddle = Paddle(pygame.Rect(10,paddleStartPosY, paddleWidth, paddleHeight))
    rightPaddle = Paddle(pygame.Rect(screenWidth-20, paddleStartPosY, paddleWidth, paddleHeight))

    ball = Ball(pygame.Rect(screenWidth/2, screenHeight/2, 5, 5), -5, 0)

    if playerPaddle == "left":
        opponentPaddleObj = rightPaddle
        playerPaddleObj = leftPaddle
    else:
        opponentPaddleObj = leftPaddle
        playerPaddleObj = rightPaddle

    lScore = 0
    rScore = 0

    # Turn blocking off so that recv() returns immediately
    # Prevent the game from freezing when nothing is sending
    client.setblocking(False)

    # Sequence number for paddle updates
    # Only accepted when number is higher than the last one from the player
    seq = 0

    # Previous ball velocity to detect bounces
    prevVx, prevVy = -5, 0

    while True:
        # Wiping the screen
        screen.fill((0,0,0))

        # Getting keypress events
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()

            # Only allow players to move their paddles
            elif playerPaddle != "spectator":
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_DOWN:
                        playerPaddleObj.moving = "down"

                    elif event.key == pygame.K_UP:
                        playerPaddleObj.moving = "up"

                    # Send rematch votes with "y" and "n" if the game is over
                    elif lScore > 4 or rScore > 4:
                        if event.key == pygame.K_y:
                            vote = make_rematch_vote("yes")
                        elif event.key == pygame.K_n:
                            vote = make_rematch_vote("no")
                        else:
                            vote = None

                        if vote is not None:
                            client.sendall(encode_message(vote))

                elif event.type == pygame.KEYUP:
                    playerPaddleObj.moving = ""

        # =========================================================================================

        # Send paddle position, only while moving
        # Don't send for spectators
        if playerPaddleObj.moving != "" and playerPaddle != "spectator":
            # One JSON message: type, paddle y position, sequence number
            msg = {"type": "paddle", "y": playerPaddleObj.rect.y, "sequence": seq}
            try:
                # Add "\n" to mark the end of message
                client.sendall((json.dumps(msg) + "\n").encode())
                # Increase seq only on successful message
                seq += 1
            except (BlockingIOError, OSError):
                # On network error, skip update
                pass

        # Read anything the server sent (never waits)
        try:
            chunk = client.recv(4096)
            if not chunk:
                # Empty read means server closed (end game)
                break
            # Add new bytes to buffer since message can arrive in pieces
            buf += chunk
        except BlockingIOError:
            # Nothing to read (continue)
            pass
        except OSError:
            # Connection lost (end game)
            break

        # Pull out each complete message
        while b"\n" in buf:
            line, _, buf = buf.partition(b"\n")
            state = json.loads(line)
            if state.get("type") == "state":
                # Reset client's paddle if the game is restarting after a game over
                if (state["left_score"] == 0 and state["right_score"] == 0) and (lScore > 4 or rScore > 4):
                    playerPaddleObj.rect.y = paddleStartPosY
                    playerPaddleObj.moving = ""

                # Spectators control nothing, so take both paddles from the server
                if playerPaddle == "spectator":
                    leftPaddle.rect.y = state["left_paddle_y"]
                    rightPaddle.rect.y = state["right_paddle_y"]
                # Server sends both paddles, so only take opponent position
                elif playerPaddle == "left":
                    opponentPaddleObj.rect.y = state["right_paddle_y"]
                else:
                    opponentPaddleObj.rect.y = state["left_paddle_y"]
                # Position comes from server, so make sure paddle isn't moved locally
                opponentPaddleObj.moving = ""

                # Play a sound when the score changes or the ball's direction flips
                if state["left_score"] + state["right_score"] > lScore + rScore:
                    pointSound.play()
                elif state["ball_vx"] * prevVx < 0 or state["ball_vy"] * prevVy < 0:
                    bounceSound.play()
                prevVx, prevVy = state["ball_vx"], state["ball_vy"]

                # Server runs ball and scoring, so copy its values
                ball.rect.x = int(state["ball_x"])
                ball.rect.y = int(state["ball_y"])
                lScore = state["left_score"]
                rScore = state["right_score"]
        
        # =========================================================================================

        # Update the player paddle and opponent paddle's location on the screen
        for paddle in [playerPaddleObj, opponentPaddleObj]:
            if paddle.moving == "down":
                if paddle.rect.bottomleft[1] < screenHeight-10:
                    paddle.rect.y += paddle.speed
            elif paddle.moving == "up":
                if paddle.rect.topleft[1] > 10:
                    paddle.rect.y -= paddle.speed

        # If the game is over, display the win message
        if lScore > 4 or rScore > 4:
            winText = "Player 1 Wins! " if lScore > 4 else "Player 2 Wins! "
            textSurface = winFont.render(winText, False, WHITE, (0,0,0))
            textRect = textSurface.get_rect()
            textRect.center = ((screenWidth/2), screenHeight/2 - 20)
            winMessage = screen.blit(textSurface, textRect)

            playAgainText = "Play again? (y/n)"
            textSurface = winFont.render(playAgainText, False, WHITE, (0,0,0))
            textRect = textSurface.get_rect()
            textRect.center = ((screenWidth/2), screenHeight/2 + 20)
            winMessage = screen.blit(textSurface, textRect)
        else:
            # Ball logic and scoring handled by server but left to fill gaps
            # ==== Ball Logic =====================================================================
            ball.updatePos()

            # If the ball makes it past the edge of the screen, update score, etc.
            if ball.rect.x > screenWidth:
                lScore += 1
                pointSound.play()
                ball.reset(nowGoing="left")
            elif ball.rect.x < 0:
                rScore += 1
                pointSound.play()
                ball.reset(nowGoing="right")
                
            # If the ball hits a paddle
            if ball.rect.colliderect(playerPaddleObj.rect):
                bounceSound.play()
                ball.hitPaddle(playerPaddleObj.rect.center[1])
            elif ball.rect.colliderect(opponentPaddleObj.rect):
                bounceSound.play()
                ball.hitPaddle(opponentPaddleObj.rect.center[1])
                
            # If the ball hits a wall
            if ball.rect.colliderect(topWall) or ball.rect.colliderect(bottomWall):
                bounceSound.play()
                ball.hitWall()
            
            pygame.draw.rect(screen, WHITE, ball)
            # ==== End Ball Logic =================================================================

        # Drawing the dotted line in the center
        for i in centerLine:
            pygame.draw.rect(screen, WHITE, i)
        
        # Drawing the player's new location
        for paddle in [playerPaddleObj, opponentPaddleObj]:
            pygame.draw.rect(screen, WHITE, paddle)

        pygame.draw.rect(screen, WHITE, topWall)
        pygame.draw.rect(screen, WHITE, bottomWall)
        scoreRect = updateScore(lScore, rScore, screen, WHITE, scoreFont)
        # Redraw whole window each frame to stop afterimages
        pygame.display.flip()
        clock.tick(60)
        
# Author: Isaac Kleinjan
# Purpose: Called when the Join button is clicked
#          Connects to the server, reads its welcome message, and starts the game
# Pre:     ip and port hold the server's address, with port being a number
#          errorLabel and app belong to the open start screen
# Post:    Shows an error and returns if the connection fails
#          Otherwise runs the game, then closes the socket and quits the app
def joinServer(ip:str, port:str, errorLabel:tk.Label, app:tk.Tk) -> None:
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # Connect to server and show if it fails
    try:
        client.connect((ip, int(port)))
    except OSError as e:
        errorLabel.config(text=f"Could not connect: {e}")
        return

    errorLabel.config(text="Connected, waiting for the other player...")
    errorLabel.update()

    # Wait for server's welcome message
    welcome, buf = read_line(client, b"")
    # Get player's side and dimensions
    side = welcome["player"]
    width = welcome["width"]
    height = welcome["height"]

    app.withdraw()
    # Pass buf so that received bytes aren't lost
    playGame(width, height, side, client, buf)
    client.close()
    app.quit()


# Author: Provided starter code
# Purpose: Displays the opening screen where the user enters the server IP and port
# Pre:     The program is run from the folder containing assets
# Post:    The window stays open until the app quits or the user closes it
def startScreen():
    app = tk.Tk()
    app.title("Server Info")

    image = tk.PhotoImage(file="./assets/images/logo.png")

    titleLabel = tk.Label(image=image)
    titleLabel.grid(column=0, row=0, columnspan=2)

    ipLabel = tk.Label(text="Server IP:")
    ipLabel.grid(column=0, row=1, sticky="W", padx=8)

    ipEntry = tk.Entry(app)
    ipEntry.grid(column=1, row=1)

    portLabel = tk.Label(text="Server Port:")
    portLabel.grid(column=0, row=2, sticky="W", padx=8)

    portEntry = tk.Entry(app)
    portEntry.grid(column=1, row=2)

    errorLabel = tk.Label(text="")
    errorLabel.grid(column=0, row=4, columnspan=2)

    joinButton = tk.Button(text="Join", command=lambda: joinServer(ipEntry.get(), portEntry.get(), errorLabel, app))
    joinButton.grid(column=0, row=3, columnspan=2)

    app.mainloop()

if __name__ == "__main__":
    startScreen()
    
    # Uncomment the line below if you want to play the game without a server to see how it should work
    # the startScreen() function should call playGame with the arguments given to it by the server this is
    # here for demo purposes only
    #playGame(640, 480,"left",socket.socket(socket.AF_INET, socket.SOCK_STREAM))