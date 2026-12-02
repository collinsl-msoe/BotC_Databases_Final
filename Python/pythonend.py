import mysql.connector


def connect():
    """Open a new connection using hardcoded variables"""
    return mysql.connector.connect(
        host="100.92.151.114",
        port=3306,
        user="partner",
        password="botc",
        database="botc"
    )


def save_game_to_db(
    date, scriptName, winningTeam, gamesNotes,
    playerNames, roles, team, abilityText, seatPosition, alignments,
    numRounds, roundActors, nightlyResults, roundActionNotes, deaths
):
    conn = connect()
    cursor = conn.cursor()

    try:
        # 1. Insert into `games` and capture the generated game_id
        played_at = f"{date[0]}-{date[1]}-{date[2]} 00:00:00"
        cursor.execute(
            """
            INSERT INTO games (script_name, played_at, winning_team, notes)
            VALUES (%s, %s, %s, %s)
            """,
            (scriptName, played_at, winningTeam, gamesNotes)
        )
        game_id = cursor.lastrowid

        # Track generated IDs by player name for foreign keys in later tables
        game_player_ids = {}  # {player_name: game_player_id}
        role_ids = {}         # {player_name: role_id}

        # 2. Insert into `players`, `roles`, and `game_players`
        for i in range(len(playerNames)):
            p_name = playerNames[i]
            r_name = roles[i]

            # Reuse player_id if player already exists, otherwise insert and grab new ID
            cursor.execute("SELECT player_id FROM players WHERE display_name = %s", (p_name,))
            row = cursor.fetchone()
            if row:
                player_id = row[0]
            else:
                cursor.execute("INSERT INTO players (display_name) VALUES (%s)", (p_name,))
                player_id = cursor.lastrowid

            # Reuse role_id if role already exists (roles.name is UNIQUE), otherwise insert
            cursor.execute("SELECT role_id FROM roles WHERE name = %s", (r_name,))
            row = cursor.fetchone()
            if row:
                role_id = row[0]
            else:
                cursor.execute(
                    "INSERT INTO roles (name, team, ability_text) VALUES (%s, %s, %s)",
                    (r_name, team[i].lower(), abilityText[i])
                )
                role_id = cursor.lastrowid

            # Insert into `game_players` and track its generated ID
            cursor.execute(
                """
                INSERT INTO game_players (game_id, player_id, seat_position, starting_role_id, alignment)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (game_id, player_id, seatPosition[i], role_id, alignments[i].lower())
            )
            game_player_ids[p_name] = cursor.lastrowid
            role_ids[p_name] = role_id

        # 3. Insert into `rounds`, `round_actions`, and `deaths`
        for r in range(numRounds):
            round_number = r + 1
            cursor.execute(
                """
                INSERT INTO rounds (game_id, round_number, phase)
                VALUES (%s, %s, %s)
                """,
                (game_id, round_number, "night")
            )
            round_id = cursor.lastrowid

            # Insert round action using the tracked actor_id and role_id
            actor_name = roundActors[r]
            cursor.execute(
                """
                INSERT INTO round_actions (round_id, actor_id, role_id, result_text, notes)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    round_id,
                    game_player_ids[actor_name],
                    role_ids[actor_name],
                    nightlyResults[r],
                    roundActionNotes[r] or None
                )
            )

            # Insert each death for this round using the tracked game_player_id
            for dead_player, cause, note in deaths[r]:
                cursor.execute(
                    """
                    INSERT INTO deaths (game_player_id, round_id, cause, notes)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (game_player_ids[dead_player], round_id, cause, note or None)
                )

        conn.commit()
        print(f"\nSuccessfully saved Game #{game_id} to the database!")

    except mysql.connector.Error as err:
        conn.rollback()
        print(f"\nDatabase error (changes rolled back): {err}")

    finally:
        cursor.close()
        conn.close()


def input_loop():
    date = []  # 1111-22-33 -> [1111,22,33]
    scriptName = ""
    winningTeam = ""
    gamesNotes = ""

    # gets the date
    repeat = True
    while repeat:
        answer = input("What date did you play this game? (YYYY-MM-DD, include dashes) \n")
        answer = answer.strip().split('-')
        if len(answer) == 3 and len(answer[0]) == 4 and len(answer[1]) == 2 and len(answer[2]) == 2:
            if answer[0].isnumeric() and answer[1].isnumeric() and answer[2].isnumeric():
                date = answer
                repeat = False

    # gets the script name (must be base script)
    repeat = True
    while repeat:
        answer = input("What script did you play? \n")
        if answer != "" and len(answer) <= 100:
            scriptName = answer
            repeat = False

    # gets num players
    numPlayers = 0
    repeat = True
    while repeat:
        answer = input("How many players? \n")
        if answer.isnumeric() and int(answer) > 0:
            numPlayers = int(answer)
            repeat = False

    playerNames = []
    roles = []
    team = []
    possibleTeams = ['townsfolk', 'outsider', 'minion', 'demon', 'traveler']
    abilityText = []
    seatPosition = []
    alignments = []

    for i in range(1, numPlayers + 1):
        # get player names (must be unique within a game)
        repeat = True
        while repeat:
            answer = input("Enter player " + str(i) + "'s name? \n").strip()
            if len(answer) <= 100 and answer != "" and answer not in playerNames:
                playerNames.append(answer)
                repeat = False

        # get role, team, and ability text
        repeat = True
        while repeat:
            answer = input("Enter " + playerNames[-1] + "'s role? \n").strip()
            if len(answer) <= 100 and answer != "":
                roles.append(answer)
                repeat = False

        repeat = True
        while repeat:
            answer = input("Enter " + playerNames[-1] + "'s team? (townsfolk/outsider/minion/demon/traveler) \n").strip().lower()
            if answer in possibleTeams:
                team.append(answer)
                repeat = False

        repeat = True
        while repeat:
            answer = input("What does " + playerNames[-1] + "'s role do? \n").strip()
            if answer != "":
                abilityText.append(answer)
                repeat = False

        # gets seatPosition (must be unique within a game) and alignment
        repeat = True
        while repeat:
            answer = input("What is " + playerNames[-1] + "'s seat position? (1-" + str(numPlayers) + ")\n")
            if answer.isnumeric():
                answer = int(answer)
                if 1 <= answer <= numPlayers and answer not in seatPosition:
                    seatPosition.append(answer)
                    repeat = False

        repeat = True
        while repeat:
            answer = input("What is " + playerNames[-1] + "'s alignment? (good/evil)\n").strip().lower()
            if answer in ["good", "evil"]:
                alignments.append(answer)
                repeat = False

    # gets how many rounds
    numRounds = 0
    repeat = True
    while repeat:
        answer = input("How many rounds were in this game?\n")
        if answer.isnumeric():
            answer = int(answer)
            if 1 <= answer:
                numRounds = answer
                repeat = False

    # loops for each round to get actor, result_text, notes, and deaths
    roundActors = []
    nightlyResults = []
    roundActionNotes = []
    deaths = []          # List of lists: [[(player_name, cause, note), ...], ...]
    alreadyDead = set()  # Prevents duplicate deaths (deaths.game_player_id is UNIQUE)

    for i in range(numRounds):
        print(f"\n--- Round {i + 1} ---")

        repeat = True
        while repeat:
            answer = input(f"Which player performed the night action? ({', '.join(playerNames)})\n").strip()
            if answer in playerNames:
                roundActors.append(answer)
                repeat = False

        repeat = True
        while repeat:
            answer = input("What were the results of the night? (<=255 chars)\n")
            if answer != "" and len(answer) <= 255:
                nightlyResults.append(answer)
                repeat = False

        answer = input("Any other notes for this round? (leave blank if no)\n")
        roundActionNotes.append(answer)

        repeat = True
        deathsThisNight = 0
        listOfDeaths = []
        while repeat:
            answer = input("How many deaths occurred? \n")
            if answer.isnumeric():
                deathsThisNight = int(answer)
                repeat = False

        for j in range(deathsThisNight):
            repeat = True
            deadPlayer = ""
            while repeat:
                answer = input(f"Which player died? ({', '.join(p for p in playerNames if p not in alreadyDead)})\n").strip()
                if answer in playerNames and answer not in alreadyDead:
                    deadPlayer = answer
                    alreadyDead.add(deadPlayer)
                    repeat = False

            repeat = True
            cause = ""
            while repeat:
                answer = input("What caused the death? (execution/demon/ability/other)\n").strip().lower()
                if answer in ['execution', 'demon', 'ability', 'other']:
                    cause = answer
                    repeat = False

            note = input("Any other notes for this death? (leave blank if no)\n")
            listOfDeaths.append((deadPlayer, cause, note))

        deaths.append(listOfDeaths)

    # winning team
    repeat = True
    while repeat:
        answer = input("What team won? (good/evil) \n").strip().lower()
        if answer == "good" or answer == "evil":
            winningTeam = answer
            gamesNotes = winningTeam.upper() + " team wins"
            repeat = False

    print('\nDate: ' + str(date))
    print('Script: ' + scriptName)
    print('Winning Team: ' + winningTeam)
    print('Games Notes: ' + gamesNotes)
    print("numPlayers: " + str(numPlayers))
    print("Player Names: " + str(playerNames))
    print("Roles: " + str(roles))
    print("Team: " + str(team))
    print("Ability: " + str(abilityText))
    print("Seat Position: " + str(seatPosition))
    print("Alignments: " + str(alignments))
    print("Number of Rounds: " + str(numRounds))
    print("Round Actors: " + str(roundActors))
    print("Nightly Results: " + str(nightlyResults))
    print("Round Action Notes: " + str(roundActionNotes))
    print("Deaths: " + str(deaths))

    # Send everything to the database
    save_game_to_db(
        date, scriptName, winningTeam, gamesNotes,
        playerNames, roles, team, abilityText, seatPosition, alignments,
        numRounds, roundActors, nightlyResults, roundActionNotes, deaths
    )


if __name__ == '__main__':
    repeat = True
    while repeat:
        answer = input("Would you like to enter game info? (y/n) \n")
        if answer == "y" or answer == "Y":
            input_loop()
        else:
            repeat = False