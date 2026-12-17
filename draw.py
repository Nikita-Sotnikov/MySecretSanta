from random import SystemRandom


def draw(members, exclusions):
    random = SystemRandom()
    choices = {}
    for person in members:
        choices[person] = [
            other for other in members
            if person != other and tuple(sorted((person, other))) not in exclusions
        ]
        random.shuffle(choices[person])

    giver_for = {}

    def assign(person, visited):
        for recipient in choices[person]:
            if recipient in visited:
                continue
            visited.add(recipient)
            previous = giver_for.get(recipient)
            if previous is None or assign(previous, visited):
                giver_for[recipient] = person
                return True
        return False

    for person in members:
        if not assign(person, set()):
            return None

    return {giver: recipient for recipient, giver in giver_for.items()}
