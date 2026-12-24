pyflightdata2
=============

[![CI](https://github.com/dmoraine/pyflightdata/actions/workflows/ci.yml/badge.svg)](https://github.com/dmoraine/pyflightdata/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pyflightdata2.svg?maxAge=2592000)](https://pypi.org/project/pyflightdata2/)
[![PyPI](https://img.shields.io/pypi/pyversions/pyflightdata2.svg?maxAge=2592000)](https://pypi.org/project/pyflightdata2/)

A simple library to get flight data from flightradar24 from within Python code.

This is a community-maintained continuation of [supercoderz/pyflightdata](https://github.com/supercoderz/pyflightdata),
which has been inactive since 2021. It fixes the Cloudflare 403 errors that broke the
original package (login and data requests were being blocked) and keeps the project
alive with modern packaging and CI. If the original project resumes active maintenance,
please prefer contributing there.

Install
-------

If the original `pyflightdata` package is installed, remove it first: both provide the same
`pyflightdata` module, and would overwrite each other.

```
pip uninstall pyflightdata pyflightdata2
pip install pyflightdata2
```

The import name is unchanged, so existing code keeps working:

```python
from pyflightdata import FlightData
```

Login
-----

No account is needed: except for downloads, everything works anonymously, within the limits of the free
flightradar24 plan (about a week of history). Log in to get what your own plan includes,
such as a longer history, the serial number and age of the aircraft of a fleet, or the
KML and CSV downloads:

```python
f = FlightData()
if f.login('me@example.com', 'my-password'):   # or FlightData('me@example.com', 'my-password')
    f.get_fleet('ba-baw')
    f.logout()
```

`login` returns `False` if it fails. There is nothing to do about Cloudflare, the library
handles it; if a request does get blocked, a warning says so (see below).

Download the track of a flight
------------------------------

With a plan that includes it, and within its quota:

```python
landed = [flight for flight in f.get_history_by_flight_number('BA117')
          if flight['status']['text'].startswith('Landed')]
track = f.download_flight_track(landed[0], 'kml')   # or 'csv'
if track:
    with open('BA117.kml', 'wb') as output:
        output.write(track)
```

Proxy
-----

```python
f = FlightData(proxy='http://user:password@localhost:3128')   # or socks5h://...
```

The proxy applies to all `FlightData` objects. `f.set_proxy(None)` stops using it.

Empty results and warnings
--------------------------

When flightradar24 blocks a request, does not know what you asked for, or changes its
pages, the methods return an empty result and emit a `FlightDataWarning` saying why.
To get an exception instead:

```python
import warnings
from pyflightdata import FlightDataWarning

warnings.simplefilter('error', FlightDataWarning)
```

Changes in 0.10.0
-----------------

flightradar24 rebuilt its data pages, which broke several methods. They work again, with
a few differences due to what the site now publishes:

- `get_countries`: no more `img` (flag); new `airports` (number of airports)
- `get_airports`: no more `lat` and `lon`; new `city` and `icao`
- `get_flights_from_to`: one record per scheduled departure for the current day and the
  next 7 days; the callsign, status and arrival time are no longer available

New: `download_flight_track`, proxy support, `FlightDataWarning`, and the flight `id` in the
`identification` of the flights history.

Tests
-----

`pytest pyflightdata/test_unit.py` runs offline and gates the CI. The other tests call
flightradar24 directly; they are informational in CI, as GitHub-hosted runners get
blocked by Cloudflare regardless of code correctness.

Licence
-------

The code for pyflightdata is licenced under MIT licence, see [LICENCE.txt](LICENCE.txt).

We dont own or store any underlying data, the API simply invokes the providers interfaces and returns the data.

Reporting issues
----------------

Please raise an issue at https://github.com/dmoraine/pyflightdata/issues if you see a data or code issue.
Pull requests are welcome.

Tools using pyflightdata
------------------------

pyflighdtata was started as a small hobby library, but it has found other users who have built interesting apps of their own.
Here is a list of the apps that we know of, if you have any other apps that you want to be listed here then please get in touch with us.

1. IATA arrivals cli - this is a neat and useful script to get the details of an airport in your command line - https://github.com/E3V3A/iata-arrivals-cli
