#!/usr/bin/env python3
"""Makes the soccer part of the season file: every game whose time is really set. make.py makes the NBA part, and each leaves the other alone.

    python3 soccer.py            needs your own free key from football-data.org in football-data-key.txt next to this file, or in FOOTBALL_DATA_KEY
    python3 soccer.py --look     only checks and compares, writes nothing

A soccer league knows its pairings all year, but the real day and time come about five weeks before, when television has chosen. Until then a whole round
stands on one and the same hour. An alarm for that would ring at the wrong time, so such a round stays out until its games really have times of their own.
Another league: one more entry under LEAGUES. Then test_soccer.py, then this.
"""
import collections, datetime as dt, json, os, pathlib, sys
from zoneinfo import ZoneInfo
import make
from make import Stop, UTC

HERE = pathlib.Path(__file__).resolve().parent
KEY, SHELF = HERE / 'football-data-key.txt', HERE
API = 'https://api.football-data.org/v4/competitions/{code}/matches?season={year}'
CREDIT = 'Football data provided by the Football-Data.org API'
# https://www.football-data.org/terms: name them, one key for one app, never put the key into open code.
SOURCE = {'from': 'football-data.org, https://www.football-data.org/terms', 'credit': CREDIT}

League = collections.namedtuple('League', 'id name code year zone first last rounds open clubs note')
Game = collections.namedtuple('Game', 'start home away round')

# clubs: their number at football-data.org, the short name, the name on the screen, and its color, bright enough for black.
LEAGUES = [League('epl', 'Premier League', 'PL', 2026, ZoneInfo('Europe/London'), dt.date(2026, 8, 21), dt.date(2027, 5, 30), 38, (dt.time(11), dt.time(21, 30)), {
    57: ('ARS', 'Arsenal', '#FF2B3A'), 58: ('AVL', 'Aston Villa', '#95BFE5'), 1044: ('BOU', 'Bournemouth', '#FA3040'), 402: ('BRE', 'Brentford', '#FF3B3B'), 397: ('BHA', 'Brighton', '#3D8BFF'),
    61: ('CHE', 'Chelsea', '#427FF7'), 1076: ('COV', 'Coventry', '#78C5F0'), 354: ('CRY', 'Palace', '#4A7CFF'), 62: ('EVE', 'Everton', '#4A7CFF'), 63: ('FUL', 'Fulham', '#FFFFFF'),
    322: ('HUL', 'Hull', '#F5A12D'), 349: ('IPS', 'Ipswich', '#427FF7'), 341: ('LEE', 'Leeds', '#FFCD00'), 64: ('LIV', 'Liverpool', '#FA3040'), 65: ('MCI', 'Man City', '#6CABDD'),
    66: ('MUN', 'Man United', '#FF3B2F'), 67: ('NEW', 'Newcastle', '#C4CED4'), 351: ('NFO', 'Forest', '#FF3B3B'), 71: ('SUN', 'Sunderland', '#FF3B3B'), 73: ('TOT', 'Tottenham', '#DCE4FF'),
}, 'Premier League games come in once their time is set, about five weeks ahead.')]


def key():
    k = os.environ.get('FOOTBALL_DATA_KEY', '').strip() or (KEY.read_text().strip() if KEY.exists() else '')
    if not k: raise Stop(f'There is no key yet. Put only your key from football-data.org into {KEY.name}. This script never shows it.')
    if len(k.split()) > 1 or not k.isascii(): raise Stop(f'{KEY.name} should hold only the key: one word, nothing else.')
    return k


def ask(l):
    return make.fetch(API.format(code=l.code, year=l.year), key(), json.loads, header='X-Auth-Token', where=KEY.name)


def read(l, answer):
    """Every pairing of the season, and which of them will not be played as they stand."""
    games, off = [], []
    for m in answer['matches']:
        ids = [m[k]['id'] for k in ('homeTeam', 'awayTeam')]
        for i, k in zip(ids, ('homeTeam', 'awayTeam')):
            if i not in l.clubs: raise Stop(f'A club the app does not know: {m[k].get("name")}, number {i}')
        g = Game(dt.datetime.strptime(m['utcDate'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=UTC), *(l.clubs[i][0] for i in ids), m['matchday'])
        games.append(g)
        if m['status'] in ('POSTPONED', 'CANCELLED', 'SUSPENDED'): off.append(g)
    return games, off


def said(l, g): return f'{g.home} against {g.away}, {g.start.astimezone(l.zone):%b %-d %H:%M}'


def settled(l, games, now):
    """The rounds whose games have times of their own. A round nobody has decided yet stands on one hour. The last round really is played all at once, so it follows the one before it."""
    by = collections.defaultdict(list)
    for g in games: by[g.round].append(g.start)
    yes = {r for r, all in by.items() if collections.Counter(all).most_common(1)[0][1] * 3 <= len(all) * 2 or min(all) < now + dt.timedelta(days=10)}
    return yes - {l.rounds} | ({l.rounds} if l.rounds - 1 in yes else set())


def check(l, games):
    """What is right about the whole season, and what is wrong."""
    good, bad, n = [], [], len(l.clubs)
    pairs = collections.Counter((g.home, g.away) for g in games)
    if len(games) != n * (n - 1) or len(pairs) != len(games) or any(h == a for h, a in pairs): bad.append(f'{len(games)} games and {len(pairs)} pairings, not {n * (n - 1)}')
    else: good.append(f'{n} clubs, and each one plays every other at home and away: {len(games)} games')
    rounds = collections.Counter(g.round for g in games)
    if set(rounds) != set(range(1, l.rounds + 1)): bad.append(f'Rounds {sorted(rounds, key=str)}, not 1 to {l.rounds}')
    for g in games:
        at = g.start.astimezone(l.zone)
        if not l.first <= at.date() <= l.last: bad.append(f'Outside the season: {said(l, g)}')
    return good, bad


def check_times(l, games):
    """These go into the file, so their times have to be real ones."""
    bad = [f'No real start time: {said(l, g)}' for g in games if not l.open[0] <= g.start.astimezone(l.zone).time() <= l.open[1]]
    return bad + [f'{t} plays {n} times on {d}' for (t, d), n in sorted(collections.Counter((t, str(g.start.astimezone(l.zone).date())) for g in games for t in g[1:3]).items()) if n > 1]


def compare(l, games, text, now):
    """Against the times the league itself announced: announced-<league>.txt. A game may have moved since then, so this is said and stops nothing."""
    here, lines = {(g.home, g.away): f'{g.start.astimezone(l.zone):%Y-%m-%d %H:%M}' for g in games}, [x.split() for x in text.splitlines() if x[:1].isdigit()]
    other = [f'{h} against {a}: announced {d} {t}, here {here.get((h, a), "not there")}' for d, t, h, a in lines if here.get((h, a)) != f'{d} {t}' and d >= str(now.date())]
    return [f'{len(lines) - len(other)} of {len(lines)} announced games are right to the minute'] + [f'LOOK, moved since? {x}' for x in other]


def rows(l, games): return [[f'{l.id}.{l.year}.{g.home}.{g.away}', int(g.start.timestamp()) // 60, f'{l.id}.{g.home}', f'{l.id}.{g.away}'] for g in games]


def main(args, now=None):
    if set(args) - {'--look'}: raise Stop(__doc__)
    now = now or dt.datetime.now(UTC)
    for l in LEAGUES:
        print(f'{l.name} {l.year} from football-data.org')
        old = json.loads(make.FILE.read_text('utf-8'))
        try: games, off = read(l, ask(l))
        except (KeyError, TypeError, ValueError) as e: raise Stop(f'football-data.org answers in another form than it did ({type(e).__name__}: {e}). Nothing was written.') from None
        good, bad = check(l, games)
        yes = settled(l, games, now)
        ready = [g for g in games if g.round in yes and g not in off]
        bad += check_times(l, ready)
        # A set time does not become unset. If many are suddenly gone, the source has a bad day.
        soon = int(now.timestamp()) // 60
        before, after = ({e[0] for e in all if e[2].startswith(l.id + '.') and e[1] > soon} for all in (old['events'], rows(l, ready)))
        gone = before - {r[0] for r in rows(l, ready)}
        if len(gone) > 5: bad.append(f'{len(gone)} games to come are gone: {", ".join(sorted(gone)[:12])}')
        for g in off: good.append(f'left out, it is postponed: {said(l, g)}')
        file = SHELF / f'announced-{l.id}.txt'
        if file.exists(): good += compare(l, ready, file.read_text('utf-8'), now)
        good.append(f'{len(ready)} games have a real time, {len(after)} of them still to come. Rounds that wait: {", ".join(map(str, sorted(set(range(1, l.rounds + 1)) - yes))) or "none"}')
        for x in good: print('  +', x)
        for x in bad[:40]: print('  WRONG:', x)
        if bad: raise Stop(f'{len(bad)} checks failed. Nothing was written, the old file is still there.')
        follows = [{'id': f'{l.id}.{short}', 'short': short, 'name': name, 'color': color} for short, name, color in l.clubs.values()]
        print('Everything is right.', make.write(l.id, l.name, rows(l, ready), old, {**SOURCE, **({'note': l.note, 'open': True} if len(ready) < len(games) else {})}, now, look='--look' in args, follows=follows))


if __name__ == '__main__':
    try: main(sys.argv[1:])
    except Stop as e: sys.exit(str(e))
