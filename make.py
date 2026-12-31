#!/usr/bin/env python3
"""Makes the NBA part of the season file of the app: every game of one regular season, right to the minute. soccer.py makes the other part.

    python3 make.py                  from SportsDataverse. Needs nothing.
    python3 make.py balldontlie      from balldontlie. Needs your own free key in the file balldontlie-key.txt next to this one.
    python3 make.py --look           only checks and compares, writes nothing. Works with both, so one source can check the other.

Nothing has to be installed. The file is only written if every check passes. Both sources give the same games the same ids.
Next season: change what stands under THE SEASON, put new games into announced.txt, run test_make.py, then this.
"""
import collections, csv, datetime as dt, io, json, os, pathlib, ssl, sys, time, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

# THE SEASON. From the NBA's announcement: https://www.nba.com/news/2026-27-nba-regular-season-schedule
NAME, YEAR = 'NBA 2026-27', 2026
FIRST, LAST = dt.date(2026, 10, 20), dt.date(2027, 4, 11)
# From this day on it is summer time in New York: seven in the evening is another hour in UTC than the day before.
SUMMER = dt.date(2027, 3, 14)
# After the group games of the NBA Cup every team gets its last two games in these days, some twice at home. The final does not count for the season.
CUP = dt.date(2026, 12, 4), dt.date(2026, 12, 10)
# Nobody is at home there. balldontlie does not say where a game is, so it stands here: the day, and who counts as the home team.
ABROAD = {('2026-11-07', 'IND'): 'Mexico City', ('2027-01-14', 'SAS'): 'Paris', ('2027-01-17', 'NOP'): 'Manchester'}

HERE = pathlib.Path(__file__).resolve().parent
# Online the file lies beside this script.
FILE = pathlib.Path(os.environ.get('SEASON_FILE') or HERE.parent / 'Packages/Sources/Core/Resources/season.json')
KEY = HERE / 'balldontlie-key.txt'
ANNOUNCED = HERE / 'announced.txt'
NEW_YORK, UTC = ZoneInfo('America/New_York'), dt.timezone.utc

# start: in UTC, or None if nobody knows it yet. home, away: the short names in the app. place: only if nobody is at home.
Game = collections.namedtuple('Game', 'start home away place')


class Stop(Exception):
    """Something is wrong, and it is said in words. Nothing was written."""


def day(g):
    """The NBA counts days in New York, and so does everybody who writes about a game."""
    return g.start.astimezone(NEW_YORK).date()


def identity(g):
    """Made from what never changes: day, home, away. So it is the same from every source, and a game that is added later moves no other one."""
    return f'nba.{day(g)}.{g.home}.{g.away}'


def said(g):
    return f'{g.away} at {g.home}, {g.start.astimezone(NEW_YORK):%b %-d %H:%M} in New York' if g.start else f'{g.away} at {g.home}'


# THE INTERNET

class Stay(urllib.request.HTTPRedirectHandler):
    """The key goes to the address it is meant for and nowhere else."""
    def redirect_request(self, *_): return None


def secure():
    context = ssl.create_default_context()
    # Python from python.org comes without certificates. The Mac has its own.
    if not context.get_ca_certs() and os.path.exists('/etc/ssl/cert.pem'): context.load_verify_locations('/etc/ssl/cert.pem')
    return context


def fetch(url, key=None, read=bytes, tries=6, wait=time.sleep, header='Authorization', where=None):
    """One answer. If the internet or the other side has a bad moment, it waits and asks again. A clear no stays a no."""
    ask = urllib.request.Request(url, headers={'User-Agent': 'schedule-file/1', **({header: key} if key else {})})
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=secure()), *([Stay] if key else []))
    for n in range(tries):
        pause = 5 * 2 ** n
        try:
            with opener.open(ask, timeout=60) as answer: return read(answer.read())
        except urllib.error.HTTPError as e:
            if e.code == 401: raise Stop(f'The key was not accepted. Look at {where or KEY.name}: only the key, nothing else.') from None
            if e.code != 429 and e.code < 500: raise Stop(f'{urllib.parse.urlsplit(url).netloc} says no ({e.code}). That is respected.') from None
            why = f'answer {e.code}'
            if e.code == 429: later = e.headers.get('Retry-After') or ''; pause = max(61, int(later) if later.isdigit() else 0)
        except (OSError, ValueError) as e:  # no connection, too slow, or half an answer
            why = f'no good answer, {type(getattr(e, "reason", e)).__name__}'
        if n + 1 < tries: print(f'  {why}, again in {pause} s'); wait(pause)
    raise Stop(f'{urllib.parse.urlsplit(url).netloc} did not answer well {tries} times ({why}). Try again later.')


# SPORTSDATAVERSE. Open data, CC BY 4.0: keep it, change it, pass it on, also in something you sell, if you say where it is from.
# https://github.com/sportsdataverse/sportsdataverse-data  README "License", DATA-USE.md. Their data starts with ESPN, whose own terms they cannot speak for.

SPORTSDATAVERSE = f'https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_schedules/nba_schedule_{YEAR + 1}.csv'
SHORT = {'GS': 'GSW', 'NO': 'NOP', 'NY': 'NYK', 'SA': 'SAS', 'UTAH': 'UTA', 'WSH': 'WAS'}


def sportsdataverse():
    games = []
    for row in csv.DictReader(io.StringIO(fetch(SPORTSDATAVERSE, read=lambda b: b.decode('utf-8')))):
        # STD is a normal game. The Cup final, the All-Star games and the playoffs are something else.
        if row['season_type'] != '2' or row['type_abbreviation'] != 'STD': continue
        start = dt.datetime.strptime(row['date'], '%Y-%m-%dT%H:%MZ').replace(tzinfo=UTC) if row['time_valid'] == 'true' else None
        home, away = (SHORT.get(row[k], row[k]) for k in ('home_abbreviation', 'away_abbreviation'))
        g = Game(start, home, away, row['venue_address_city'] if row['neutral_site'] == 'true' else None)
        # The same moment stands there twice: in UTC, and on the clock of New York.
        if start and dt.datetime.strptime(row['game_date_time'], '%Y-%m-%dT%H:%M:%S.%f%z') != start: raise Stop(f'Two different times: {said(g)}')
        if row['status_type_name'] in ('STATUS_POSTPONED', 'STATUS_CANCELED'): print('  left out, it is postponed:', said(g)); continue
        if start and g.place != ABROAD.get((str(day(g)), home)): raise Stop(f'Is anybody at home? {said(g)}, {g.place}. Look at ABROAD.')
        games.append(g)
    return games


# BALLDONTLIE. Terms, section 6: keep it, change it, pass it on, in free and paid apps, without naming them. https://www.balldontlie.io/terms
# The form of the answers: https://docs.balldontlie.io/#get-all-games

BALLDONTLIE = 'https://api.balldontlie.io/v1/games'
HOW_TO_GET_A_KEY = f'''There is no key yet. Only you can make one, it is free:
  1. Open https://app.balldontlie.io/signup, make a free account and copy the API key.
  2. Put only the key into this file: {KEY}
  3. Run this again. It takes about 3 minutes.
The key stays on this Mac. It is not in the app, and this script never shows it.'''


def balldontlie(wait=time.sleep):
    key = KEY.read_text().strip() if KEY.exists() else ''
    if not key: raise Stop(HOW_TO_GET_A_KEY)
    if len(key.split()) > 1 or not key.isascii(): raise Stop(f'{KEY.name} should hold only the key: one word, nothing else.')
    games, cursor = [], None
    for page in range(1, 41):
        # The free plan allows 5 questions a minute.
        if page > 1: wait(13)
        ask = {'seasons[]': YEAR, 'start_date': FIRST, 'end_date': LAST + dt.timedelta(days=1), 'per_page': 100, **({'cursor': cursor} if cursor else {})}
        answer = fetch(f'{BALLDONTLIE}?{urllib.parse.urlencode(ask)}', key, json.loads, wait=wait)
        for g in answer['data']:
            if g['postseason'] or g.get('ist_stage') == 'Championship': continue
            start = dt.datetime.strptime(g['datetime'][:16], '%Y-%m-%dT%H:%M').replace(tzinfo=UTC) if g.get('datetime') else None
            home, away = g['home_team']['abbreviation'], g['visitor_team']['abbreviation']
            game = Game(start, home, away, ABROAD.get((str(start.astimezone(NEW_YORK).date()), home)) if start else None)
            if g.get('status_state') in ('postponed', 'canceled'): print('  left out, it is postponed:', said(game)); continue
            # The day comes from the start, in New York. So it does not matter what they mean by "date", and the games after the last day are not ours.
            if not start or FIRST <= day(game) <= LAST: games.append(game)
        cursor = (answer.get('meta') or {}).get('next_cursor')
        print(f'  page {page}: {len(games)} games')
        if not cursor: return games
    raise Stop('The pages of balldontlie do not end.')


# source: how to get it, and what the app has to say about it: one line at the end of You, in the words they ask for. It has to fit there, a test of the app looks after that.
SOURCES = {'sportsdataverse': (sportsdataverse, 'Data: SportsDataverse (sportsdataverse.org), CC BY 4.0', {
               'from': 'SportsDataverse (sportsdataverse.org), https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nba_schedules',
               'license': 'CC BY 4.0, https://creativecommons.org/licenses/by/4.0/', 'changed': 'Only the teams, the start and the place were taken, in another form.'}),
           'balldontlie': (balldontlie, None, {'from': 'balldontlie, https://www.balldontlie.io/terms section 6'})}


# THE CHECKS

def check(games, teams):
    """What is right about these games, and what is wrong. The file is only written if nothing is wrong."""
    good, bad = [], []
    bad += [f'No start time: {said(g)}' for g in games if not g.start]
    games = [g for g in games if g.start]
    strange = sorted({t for g in games for t in g[1:3]} - set(teams))
    if strange: return good, bad + [f'Teams the app does not know: {", ".join(strange)}']
    if len(teams) != 30: bad.append(f'{len(teams)} teams, not 30')
    if len(games) != 1230: bad.append(f'{len(games)} games, not 1,230')

    home, away = (collections.Counter(g[i] for g in games) for i in (1, 2))
    off = [t for t in teams if home[t] + away[t] != 82]
    bad += [f'{t} has {home[t] + away[t]} games, not 82' for t in off]
    if not off: good.append(f'{len(teams)} teams with 82 games each')
    # 41 at home and 41 away. Only the Cup may change that, and only by one.
    uneven = [t for t in teams if t not in off and home[t] != 41]
    for t in uneven:
        week = sorted(g for g in games if t in g[1:3] and CUP[0] <= day(g) <= CUP[1])
        hosts = sum(g.home == t for g in week)
        story = f'{t} has {home[t]} games at home and {away[t]} away'
        if len(week) == 2 and home[t] - hosts == away[t] - (2 - hosts) == 40: good.append(f'{story}, because of the NBA Cup: ' + ' and '.join(f'{"home against" if g.home == t else "at"} {g.away if g.home == t else g.home} on {day(g):%b %-d}' for g in week))
        else: bad.append(f'{story}, and the Cup does not explain it')
    if not off: good.append(f'{len(teams) - len(uneven)} teams with 41 games at home and 41 away')

    bad += [f'{t} plays {n} times on {d}' for (t, d), n in sorted(collections.Counter((t, str(day(g))) for g in games for t in g[1:3]).items()) if n > 1]
    days = sorted({day(g) for g in games})
    if days and (days[0], days[-1]) != (FIRST, LAST): bad.append(f'From {days[0]} to {days[-1]}, not from {FIRST} to {LAST}')
    elif days: good.append(f'{len(games):,} games on {len(days)} days, from {FIRST:%B %-d, %Y} to {LAST:%B %-d, %Y}')
    # A time nobody knows yet is often written as midnight. No game starts between 11:30 PM and 10 AM in New York, also none in Europe.
    bad += [f'No real start time: {said(g)}' for g in games if not dt.time(10) <= g.start.astimezone(NEW_YORK).time() <= dt.time(23, 30)]
    missing = [f'{who} on {when} in {where}' for (when, who), where in ABROAD.items() if (when, who, where) not in {(str(day(g)), g.home, g.place) for g in games}]
    if missing: bad.append(f'Not there: {", ".join(missing)}')
    else: good.append('Nobody is at home in ' + ', '.join(ABROAD.values()))
    return good, bad


def compare(games, text, now):
    """The same games as other pages announced them. One that is over may differ: it began late or was moved. One to come should not."""
    mine = {(str(day(g)), g.away, g.home): g for g in games}
    lines = {tuple(l.split()[:4]) for l in text.splitlines() if l[:1].isdigit()}
    same, over, other = [], [], []
    for d, a, h, clock in sorted(lines):
        g = mine.get((d, a, h))
        if g and f'{g.start.astimezone(NEW_YORK):%H:%M}' == clock: same.append(g)
        else: (over if d < str(now) else other).append(f'{a} at {h}, {d} {clock} was announced, ' + (f'here it is {g.start.astimezone(NEW_YORK):%H:%M}' if g else 'here it is not on that day'))
    good = [f'{len(same)} of {len(lines)} announced games are right to the minute, {sum(day(g) >= SUMMER for g in same)} of them after the clocks change on {SUMMER:%B %-d}']
    if over: good.append(f'{len(over)} that differ are over: ' + '; '.join(over))
    # A few may have been moved since. Many mean that the hours are wrong.
    bad = [f'{len(other)} announced games to come differ: ' + '; '.join(other[:12])] if len(other) * 20 > len(lines) else []
    if other and not bad: good.append(f'LOOK AT THESE. {len(other)} to come differ, maybe the NBA moved them: ' + '; '.join(other))
    return good, bad


# THE FILE

def rows(games):
    """As they stand in the file."""
    return [[identity(g), int(g.start.timestamp()) // 60, f'nba.{g.home}', f'nba.{g.away}'] + ([g.place] if g.place else []) for g in games]



def write(league, title, rows, old, source, now, look=False, follows=None):
    """One league gets new games, every other league in the file stays as it is. The same games always give the same file, down to the last letter. Says what is new.
    `source`: where they are from. Its `credit` and `note` are what the app says about them, `open` says that more games are coming."""
    line = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':'))
    of = lambda id: id.split('.')[0]
    teams = [f for f in old['follows'] if of(f['id']) != league] + follows if follows else old['follows']
    order = list(dict.fromkeys(of(f['id']) for f in teams))
    rows = [e for e in old['events'] if of(e[2]) != league] + rows
    rows.sort(key=lambda r: (r[1], r[0]))
    # Before there were two leagues the NBA's source stood there alone.
    was = old.get('source') or {}
    if 'from' in was: was = {'nba': {**was, **({'credit': old['credit']} if old.get('credit') else {})}}
    sources = {l: s for l in order if (s := source if l == league else was.get(l))}
    names = {l: n for l in order if (n := title if l == league else (old.get('leagues') or {'nba': 'NBA'}).get(l))}
    say = lambda k, between: {k: t} if (t := between.join(s[k] for s in sources.values() if s.get(k))) else {}
    head = {'format': 1, 'name': f'{" and ".join(names.values())} {NAME.split()[-1]}', 'made': f'{now:%Y-%m-%dT%H:%MZ}', **say('credit', '. '), **say('note', ' '), **({'open': o} if (o := [l for l, s in sources.items() if s.get('open')]) else {}), 'leagues': names, 'source': sources}
    body = lambda head: '{\n' + ''.join(f'  "{k}": {json.dumps(v, ensure_ascii=False)},\n' for k, v in head.items()) + '  "follows": [\n    ' + ',\n    '.join(map(line, teams)) + '\n  ],\n  "events": [\n    ' + ',\n    '.join(map(line, rows)) + '\n  ]\n}\n'
    # Nothing new: then it keeps its old date too.
    if FILE.read_text('utf-8') == body({**head, 'made': old.get('made')}): return 'The same games as before, so the file stays as it is.'
    was, now = ({e[0]: e[1:] for e in f} for f in (old['events'], rows))
    news = f'Against the file before: {len(now.keys() - was.keys())} new games, {len(was.keys() - now.keys())} gone, {sum(was[k] != now[k] for k in was.keys() & now.keys())} changed.'
    if look: return f'Nothing was written, because you only wanted to look. {news}'
    aside = FILE.with_suffix('.new')
    aside.write_text(body(head), 'utf-8')
    if json.loads(aside.read_text('utf-8'))['events'] != rows: aside.unlink(); raise Stop('The file did not come back the way it was written.')
    os.replace(aside, FILE)
    return f'Written: {FILE} ({FILE.stat().st_size // 1000} KB). {news}'


def main(args):
    names = [a for a in args if a != '--look'] or ['sportsdataverse']
    if len(names) != 1 or names[0] not in SOURCES: raise Stop(__doc__)
    get, credit, source = SOURCES[names[0]]
    old, now = json.loads(FILE.read_text('utf-8')), dt.datetime.now(UTC)
    today, teams = now.astimezone(NEW_YORK).date(), [f['short'] for f in old['follows'] if f['id'].startswith('nba.')]
    print(f'{NAME} from {names[0]}')
    try: games = get()
    except (KeyError, TypeError, ValueError) as e: raise Stop(f'{names[0]} answers in another form than it did ({type(e).__name__}: {e}). Somebody has to look at this script. Nothing was written.') from None
    # The All-Star games have teams of their own.
    games = [g for g in games if g.home in teams or g.away in teams]
    good, bad = check(games, teams)
    if not bad: good, bad = (a + b for a, b in zip((good, bad), compare(games, ANNOUNCED.read_text('utf-8'), today)))
    for l in good: print('  +', l)
    for l in bad[:40]: print('  WRONG:', l)
    if bad: raise Stop(f'{len(bad)} checks failed. Nothing was written, the old file is still there.')
    print('Everything is right.', write('nba', 'NBA', rows(games), old, {**source, **({'credit': credit} if credit else {})}, now, look='--look' in args))


if __name__ == '__main__':
    try: main(sys.argv[1:])
    except Stop as e: sys.exit(str(e))
