def pedal_action(program: int, programs: tuple[int, ...]) -> int | None:
    """Which mode a program change selects.

    Programs are numbered 1–128, as on the pedal and in MainStage.
    None means the message should go on to MainStage. A number used by
    more than one mode is left alone, so it cannot swallow every patch.
    """
    hits = [index for index, number in enumerate(programs, start=1) if number > 0 and number == program]
    if len(hits) == 1:
        return hits[0]
    return None
