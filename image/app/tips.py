"""How old the last block of a node is, for the status screen."""

# Blocks come about every ten minutes. Four hours without one is no longer chance.
LATE = 4 * 3600
# Consensus lets a block be stamped up to two hours ahead of the clock.
AHEAD = 2 * 3600


def age(tip, now):
    """Seconds since the last block, or None when it is not known."""
    return int(now) - tip if isinstance(tip, int) else None


def label(tip, now):
    """'9 days old' for a late block, 'in the future' for a clock that is behind, else ''."""
    seconds = age(tip, now)
    if seconds is None:
        return ''
    if seconds < -AHEAD:
        return 'in the future'
    if seconds < LATE:
        return ''
    if seconds < 48 * 3600:
        return f'{seconds // 3600} hours old'
    return f'{seconds // 86400:,} days old'


def notes(tips, now):
    """The lines that say what a marked row means."""
    labels = [label(tip, now) for tip in tips]
    lines = []
    if 'in the future' in labels:
        lines.append("This computer's clock is behind the blocks. Do not trust an age shown here.")
    if any(text.endswith('old') for text in labels):
        lines.append('An old block: that node is behind the chain. Do not judge a time lock by it.')
    return lines
