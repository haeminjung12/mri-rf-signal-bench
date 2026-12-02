"""Course-week routes from the 2026 MR Engineering lab plan. Pages count the PDF cover."""
from dataclasses import dataclass
from html import escape


@dataclass(frozen=True)
class Week:
    lab: str
    title: str
    task: str
    pages: tuple = ()


WEEKS = (
    Week('Lab 0', 'Introduction to Python and lab tour', 'Change the duration of a hard pulse. Measure the distance from the spectrum peak to its first null.', (2, 6)),
    Week('Lab 1', 'Introduction to the AD2 SDK', 'Generate an RF burst and digitize it. Compare the programmed frequency with the frequency visible in the scope samples.', (7, 15)),
    Week('Lab 2', 'Pulse sequence programming on the AD2', 'Program the RF pulse timing, then move the scope acquisition window to capture each burst.', (16, 28)),
    Week('Lab 3', 'The RF transmit front end', 'Trace an excitation and refocusing pulse through the attenuator and T/R switch. Compare voltage and RF power at the load.', (29, 42)),
    Week('Lab 4', 'The RF receive front end', 'Follow a known tone from T2 to IF OUT. Switch to the 50 Ω termination to measure the receiver noise.', (43, 54)),
    Week('Lab 5', 'The RF coil', 'Find the operating frequency, then tune and match a solenoid. Inspect how the reflection minimum and coil Q change.', (55, 64)),
    Week('Lab 6 · Part I', 'Obtaining a spin echo', 'Find the water resonance, set the RF drive, and locate the echo relative to the refocusing pulse.', (65, 72)),
    Week('Lab 6 · Part II', 'Shimming and improving your echo', 'Hold the phantom and RF settings fixed. Adjust X and Z DC offsets and measure the change in echo linewidth.', (73, 77)),
    Week('Exam 2', 'Review of Labs 1–6', 'Revisit the sequence and measurements leading from a programmed RF pulse to a shimmed echo.'),
    Week('Lab 7', 'Frequency encoding', 'Run a Z readout. Compare the gradient drive, ADC window and projection profile as you change the requested resolution.', (78, 84)),
    Week('Lab 8', 'Projection Reconstruction Imaging', 'Record a zero-gradient reference, then acquire projections at different angles. Watch the sinogram and reconstruction fill.', (85, 89)),
    Week('Lab 9 / Lab 10', 'Phase encoding and project work', 'Graduate sections acquire phase-encoded lines. Undergraduate sections finish Lab 8 or begin their chosen project.', (90, 90)),
    Week('Lab 10', 'Projects', 'Measure relaxation from a series of simulated echoes. Compare the fitted time constant with the phantom setting.', (91, 92)),
    Week('Open lab', 'Thanksgiving week', 'Continue your project or revisit an acquisition during open lab.'),
    Week('Exam 3', 'Project demonstration', 'Use your project results for the three-minute demonstration and one-minute question period. Exam 3 covers Labs 1–10.'),
)

MANUAL = '/course/lab-manual.pdf'
SCHEDULE = '/course/lab-plan.pdf'


def path(n):
    return f'/labs/week-{n}'


def link(n, caption=None):
    return f'<a href="{path(n)}">{escape(caption or WEEKS[n-1].title)}</a>'


def timetable():
    rows = ''.join(f'<li><a href="{path(n)}"><span>Week {n}</span><span>{escape(w.lab)}{" · Exam 1" if n==4 else ""}</span>'
                   f'<strong>{escape(w.title)}</strong></a></li>' for n,w in enumerate(WEEKS, 1))
    return ('<div class="page-heading"><h1>Course labs</h1>'
            f'<a href="{SCHEDULE}">Course schedule (PDF)</a></div>'
            f'<ol class="timetable" aria-label="Labs by course week">{rows}</ol>')


def experiment(n):
    week = WEEKS[n-1]
    if n == 9:
        review = ''.join(f'<li>{link(i, WEEKS[i-1].lab + " · " + WEEKS[i-1].title)}</li>' for i in range(2,9))
        body = f'<ul class="review-links">{review}</ul>'
    elif n in (14,15):
        body = f'<p>{link(13,"Open the Lab 10 project")}</p>'
    else:
        module = 'weekly_early' if n<=4 else 'weekly_hardware' if n<=8 else 'weekly_imaging'
        body = (f'<section id="weekExperiment" aria-label="Lab experiment"></section>'
                f'<script defer src="/weekly.js"></script><script defer src="/{module}.js"></script>'
                '<script defer src="/weekly_start.js"></script>')
        if n==4:
            body += '<p class="course-note">Also this week · Exam 1 covers Labs 0–2.</p>'
    if week.pages:
        first,last = week.pages
        pages = f'p. {first}' if first==last else f'pp. {first}–{last}'
        source = f'<a href="{MANUAL}#page={first}">Lab manual · {pages}</a>'
    else:
        source = f'<a href="{SCHEDULE}">Course schedule (PDF)</a>'
    options = ''.join(f'<option value="{path(i)}" {"selected" if i==n else ""}>Week {i} · {escape(w.lab)}</option>'
                      for i,w in enumerate(WEEKS,1))
    previous = link(n-1,'← Previous week') if n>1 else ''
    following = link(n+1,'Next week →') if n<len(WEEKS) else ''
    return (f'<nav class="week-nav" aria-label="Choose a week"><label>Course week <select onchange="location.assign(this.value)">{options}</select></label>'
            f'<span>{previous}{following}</span></nav><div class="page-heading"><h1>{escape(week.title)}</h1>{source}</div>'
            f'<p class="task">{escape(week.task)}</p>{body}')


def render(n=None):
    title = f'Week {n} · {WEEKS[n-1].title}' if n else 'Course labs'
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)} · MR Engineering</title><link rel="stylesheet" href="/weekly.css"></head>'
            f'<body data-week="{n or 0}"><header class="course-head"><a href="/">RF signal bench</a><span>/</span><a href="/labs">Course labs</a></header>'
            f'<main>{experiment(n) if n else timetable()}</main></body></html>').encode()
