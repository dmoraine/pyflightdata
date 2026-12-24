# MIT License
#
# Copyright (c) 2020 Hari Allamraju
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""Offline unit tests.

Unlike the other ``test_*`` modules in this package, nothing here touches the
network. Every test exercises pure parsing/filtering/state logic, so the suite
runs deterministically in CI where flightradar24 is unreachable (Cloudflare
blocks GitHub-hosted runners). Anything that would make an HTTP request is
either fed canned input or monkeypatched.
"""

import html
import json
import time
import warnings
from datetime import datetime

import pytest

from . import common, conftest
from .common import FlightDataWarning, ProcessorMixin
from .common_fr24 import FR24, country_name, country_slug
from .flightdata import FlightData
from .json_helper import fltr
from .utils import nowtimestamp_millis, totimestamp


# ---------------------------------------------------------------------------
# json_helper.fltr
# ---------------------------------------------------------------------------

class TestFltr(object):

    def test_removes_top_level_and_nested_keys(self):
        node = {'id': 1, 'name': 'AI101', 'nested': {'hex': 'abc', 'keep': 'v'}}
        out = fltr(node, ['id', 'hex'])
        assert 'id' not in out
        assert out['name'] == 'AI101'
        assert 'hex' not in out['nested']
        assert out['nested']['keep'] == 'v'

    def test_non_string_scalars_are_preserved(self):
        out = fltr({'count': 3, 'ratio': 1.5}, [])
        assert out['count'] == 3
        assert out['ratio'] == 1.5

    def test_bool_is_kept_as_bool(self):
        # isinstance(True, int) is True in Python, so bools take the int branch
        # and are returned unchanged rather than stringified.
        assert fltr({'flag': True}, [])['flag'] is True

    def test_timestamp_keys_are_expanded(self):
        out = fltr({'updated': 1609459200}, [])
        assert out['updated'] == 1609459200
        assert out['updated_millis'] == 1609459200 * 1000
        # date/time strings are local-tz dependent; assert shape not value
        assert len(out['updated_date']) == 8 and out['updated_date'].isdigit()
        assert len(out['updated_time']) == 4 and out['updated_time'].isdigit()

    def test_non_timestamp_int_is_not_expanded(self):
        out = fltr({'seats': 180}, [])
        assert out['seats'] == 180
        assert 'seats_millis' not in out

    def test_empty_dict_returns_none(self):
        assert fltr({}, []) is None

    def test_dict_reduced_to_empty_returns_none(self):
        assert fltr({'id': 1}, ['id']) is None

    def test_empty_list_returns_none(self):
        assert fltr([], []) is None

    def test_list_drops_entries_that_reduce_to_empty(self):
        out = fltr([{'id': 1}, {'name': 'x'}], ['id'])
        assert out == [{'name': 'x'}]


# ---------------------------------------------------------------------------
# utils
# ---------------------------------------------------------------------------

class TestUtils(object):

    def test_totimestamp_epoch_is_zero(self):
        assert totimestamp(datetime(1970, 1, 1)) == 0

    def test_totimestamp_known_value(self):
        # 2021-01-01T00:00:00 == 1609459200 seconds since the epoch
        assert totimestamp(datetime(2021, 1, 1)) == 1609459200

    def test_nowtimestamp_is_int_seconds(self):
        v = nowtimestamp_millis()
        assert isinstance(v, int)
        # within a few seconds of the real epoch-seconds clock
        assert abs(v - int(time.time())) < 5


# ---------------------------------------------------------------------------
# common.ProcessorMixin
# ---------------------------------------------------------------------------

class TestProcessorMixin(object):

    p = ProcessorMixin()

    def test_json_loads_byteified_from_bytes(self):
        out = self.p.json_loads_byteified(b'{"a": "b", "n": 1}')
        assert out['a'] == 'b'
        assert out['n'] == 1

    def test_json_loads_byteified_from_str(self):
        out = self.p.json_loads_byteified('{"nested": {"k": "v"}}')
        assert out['nested']['k'] == 'v'

    def test_encode_and_get_plain_string(self):
        assert self.p.encode_and_get('hello') == 'hello'

    def test_encode_and_get_replaces_nbsp_with_space(self):
        # a non-breaking space (\xa0) should come back as a regular space
        assert self.p.encode_and_get('a\xa0b') == 'a b'

    def test_get_soup_or_none_on_bad_input(self):
        # BeautifulSoup happily parses None-ish content only when given bytes/str;
        # None triggers the guarded except and yields None
        assert self.p.get_soup_or_none(None) is None


# ---------------------------------------------------------------------------
# common_fr24.FR24 - pure logic, no network
# ---------------------------------------------------------------------------

class TestFR24State(object):

    def test_check_last_key_resets_timestamp_on_new_key(self):
        fr = FR24()
        fr.timestamp = '999'
        fr.last_key = 'AI101'
        fr.check_last_key('AI202')
        assert fr.timestamp == ''
        assert fr.last_key == 'AI202'

    def test_check_last_key_keeps_timestamp_for_same_key(self):
        fr = FR24()
        fr.timestamp = '999'
        fr.last_key = 'AI101'
        fr.check_last_key('AI101')
        assert fr.timestamp == '999'

    def test_filter_and_get_data_handles_empty(self):
        fr = FR24()
        assert fr.filter_and_get_data(None) == []
        assert fr.filter_and_get_data([]) == []

    def test_filter_and_get_data_filters_noise_keys(self):
        fr = FR24()
        out = fr.filter_and_get_data([{'id': 1, 'callsign': 'SIA', 'logo': 'x'}])
        assert 'id' not in out
        assert 'logo' not in out
        assert out['callsign'] == 'SIA'

    def test_process_raw_flight_data_captures_last_timestamp(self):
        fr = FR24()
        data = [
            {'time': {'other': {'updated': 111}}},
            {'time': {'other': {'updated': 222}}},
        ]
        result = fr.process_raw_flight_data(data)
        assert result is data
        assert fr.timestamp == 222

    def test_process_raw_flight_data_empty_clears_timestamp(self):
        fr = FR24()
        fr.timestamp = 'stale'
        fr.process_raw_flight_data([])
        assert fr.timestamp == ''


# ---------------------------------------------------------------------------
# Inertia.js pages (/data/...), using trimmed copies of the real payloads
# ---------------------------------------------------------------------------

class _Response(object):
    def __init__(self, status_code=200, content=b'', headers=None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}


def _page(component, **props):
    data = json.dumps({'component': component, 'props': props, 'url': '/'})
    return _Response(content=(
        '<!DOCTYPE html><html><body><div id="app" data-page="{0}"></div>'
        '</body></html>').format(html.escape(data)).encode('utf-8'))


CHALLENGE = _Response(403, b'<title>Just a moment...</title>',
                      {'cf-mitigated': 'challenge'})


@pytest.fixture
def site(monkeypatch):
    """Serve canned responses, in order, and record the requested URLs."""
    class Site(object):
        def __init__(self):
            self.urls = []
            self.responses = []

        def serve(self, *responses):
            self.responses = list(responses)

        def get(self, url, **kwargs):
            self.urls.append(url)
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

    fake = Site()
    monkeypatch.setattr(FlightData.session, 'get', fake.get)
    monkeypatch.setattr(common.time, 'sleep', lambda seconds: None)
    return fake


@pytest.fixture
def no_warning():
    with warnings.catch_warnings():
        warnings.simplefilter('error', FlightDataWarning)
        yield


@pytest.mark.usefixtures('no_warning')
class TestPages(object):

    AIRCRAFT = {'registration': 'G-TTNA', 'msn': '08108', 'type': 'Airbus A320-251N',
                'typeCode': 'A20N', 'age': 8}
    LHR = {'id': 1942, 'name': 'London Heathrow Airport', 'iata': 'LHR', 'icao': 'EGLL'}
    JFK = {'id': 1598, 'name': 'New York John F. Kennedy International Airport',
           'iata': 'JFK', 'icao': 'KJFK'}

    def test_countries(self, site):
        site.serve(_page('Data/Airports', airportsByCountry=[
            {'id': 1, 'name': 'AFGHANISTAN', 'total': 14}]))
        assert FlightData().get_countries() == [
            {'country': 'Afghanistan', 'airports': 14}]
        # Plain http gets challenged by Cloudflare
        assert site.urls[0].startswith('https://')

    def test_airports(self, site):
        site.serve(_page('Data/AirportsByCountry', airports=[
            {'id': 822, 'slug': 'x', 'name': 'São "Test" Airport', 'city': 'Delhi',
             'iata': 'DEL', 'icao': 'VIDP', 'total': 11524, 'url': '/x'}]))
        assert FlightData().get_airports('Myanmar (Burma)') == [
            {'name': 'São "Test" Airport', 'city': 'Delhi', 'iata': 'DEL', 'icao': 'VIDP'}]
        assert site.urls == ['https://www.flightradar24.com/data/airports/myanmar-burma']

    def test_airlines(self, site):
        site.serve(_page('Data/Airlines', airlines=[
            {'name': 'Aegean Airlines', 'iata': 'A3', 'icao': 'AEE', 'aircraft': 64,
             'url': '/data/airlines/a3-aee', 'logoUrl': 'https://cdn/80.png'},
            {'name': 'AEROSPEED', 'iata': None, 'icao': 'AFM', 'aircraft': 8,
             'url': '/data/airlines/afm', 'logoUrl': None}]))
        assert FlightData().get_airlines() == [
            {'title': 'Aegean Airlines', 'airline-code': 'a3-aee', 'callsign': 'A3 / AEE',
             'fleet-size': '64 aircraft', 'img': 'https://cdn/80.png'},
            {'title': 'AEROSPEED', 'airline-code': 'afm', 'callsign': 'AFM',
             'fleet-size': '8 aircraft'}]

    def test_fleet_authenticated(self, site):
        site.serve(_page('Data/AirlineFleet', fleet={'families': [
            {'aircraft': [self.AIRCRAFT]},
            {'aircraft': [dict(self.AIRCRAFT, registration='G-XLEA')]}]}))
        f = FlightData()
        f.AUTH_TOKEN = 'tok'
        fleet = f.get_fleet('ba-baw')
        assert [aircraft['reg'] for aircraft in fleet] == ['G-TTNA', 'G-XLEA']
        assert fleet[0] == {
            'reg': 'G-TTNA', 'type': 'Airbus A320-251N', 'msn': '08108', 'age': '8'}

    def test_fleet_anonymous(self, site):
        locked = dict(self.AIRCRAFT, msn=None, age=None)
        site.serve(_page('Data/AirlineFleet',
                         fleet={'locked': True, 'families': [{'aircraft': [locked]}]}))
        fleet = FlightData().get_fleet('ba-baw')
        assert fleet[0]['msn'] == 'requires user login'
        assert fleet[0]['age'] == 'requires user login'

    def test_brand_new_aircraft_is_not_masked(self):
        out = FR24().process_raw_airline_fleet_data([dict(self.AIRCRAFT, age=0)], True)
        assert out[0]['age'] == '0'

    def test_metars_hist(self, site):
        site.serve(_page('Data/AirportWeather', weatherHistory=[
            {'timeUtc': 1798123800, 'metar': 'EGLL 241450Z AUTO 25015KT'}]))
        assert FlightData().get_airport_metars_hist('LHR') == {
            '2026-12-24 14:50:00': 'EGLL 241450Z AUTO 25015KT'}

    def test_flights_from_to(self, site):
        airline = {'name': 'British Airways', 'iata': 'BA', 'icao': 'BAW'}
        site.serve(_page('Data/AirportRoutes', airport=self.LHR, selectedAirport=self.JFK,
                         schedule={'days': ['2026-12-24', '2026-12-25'], 'flights': [
                             {'flightNumber': 'BA113', 'airline': airline, 'departures': {
                                 '2026-12-24': {'time': 1798130400, 'aircraft': 'B78X'},
                                 '2026-12-25': {'time': 1798216800, 'aircraft': 'B789'}}},
                             {'flightNumber': 'BA115', 'airline': None, 'departures': {
                                 '2026-12-24': {'time': 1798121700, 'aircraft': 'B789'}}},
                             {'flightNumber': 'BA999', 'airline': airline, 'departures': []},
                         ]}))
        flights = FlightData().get_flights_from_to('LHR', 'JFK')
        assert site.urls == ['https://www.flightradar24.com/data/airports/LHR/routes?to=JFK']
        assert [(f['identification']['number']['default'],
                 f['time']['scheduled']['departure']) for f in flights] == [
            ('BA115', 1798121700), ('BA113', 1798130400), ('BA113', 1798216800)]
        assert flights[1]['airline'] == {
            'name': 'British Airways', 'code': {'iata': 'BA', 'icao': 'BAW'}}
        assert flights[1]['airport']['origin']['code']['iata'] == 'LHR'
        assert flights[1]['airport']['destination']['code']['icao'] == 'KJFK'
        assert flights[1]['aircraft']['model']['code'] == 'B78X'
        # Read by existing users of this method, e.g. iata-arrivals-cli
        assert flights[1]['identification']['callsign'] == 'None'
        assert flights[1]['aircraft']['model']['text'] == 'None'
        assert flights[1]['status']['text'] == 'None'
        assert flights[1]['time']['estimated']['departure'] == 'None'

    def test_no_direct_flight_is_not_an_anomaly(self, site):
        site.serve(_page('Data/AirportRoutes', airport=self.LHR, selectedAirport=self.JFK,
                         schedule={'days': [], 'flights': []}))
        assert FlightData().get_flights_from_to('LHR', 'JFK') == []


class TestFailuresAreReported(object):

    CALLS = [('get_countries',), ('get_airports', 'India'), ('get_airlines',),
             ('get_fleet', 'ba-baw'), ('get_airport_metars_hist', 'LHR'),
             ('get_flights_from_to', 'LHR', 'JFK')]

    @pytest.mark.parametrize('call', CALLS, ids=lambda call: call[0])
    @pytest.mark.parametrize('response, message', [
        (CHALLENGE, 'Cloudflare'),
        (_Response(404), 'HTTP 404'),
        (_Response(content=b'<html><table></table></html>'), 'changed its page format'),
        (_page('Data/SomethingElse'), 'probably unknown'),
        (ConnectionError('down'), 'request failed'),
    ], ids=['challenge', '404', 'old-page', 'redirected', 'network'])
    def test_warns_and_returns_empty(self, site, call, response, message):
        site.serve(response)
        with pytest.warns(FlightDataWarning, match=message):
            assert len(getattr(FlightData(), call[0])(*call[1:])) == 0
        assert len(site.urls) == 1  # no pointless retry

    def test_missing_prop(self, site):
        site.serve(_page('Data/Airlines', renamed=[]))
        with pytest.warns(FlightDataWarning, match="'airlines' is missing"):
            assert FlightData().get_airlines() == []

    def test_unknown_destination(self, site):
        site.serve(_page('Data/AirportRoutes', airport=TestPages.LHR,
                         selectedAirport=None, schedule=None))
        with pytest.warns(FlightDataWarning, match='destination'):
            assert FlightData().get_flights_from_to('LHR', 'ZZZ') == []

    def test_transient_error_is_retried(self, site, no_warning):
        site.serve(_Response(503), _Response(content=b'ok'))
        assert ProcessorMixin().get_page_or_none('https://x/') == b'ok'

    def test_token_is_not_leaked(self, site):
        site.serve(CHALLENGE)
        with pytest.warns(FlightDataWarning) as caught:
            ProcessorMixin().get_page_or_none('https://x/list.json?token=secret')
        assert 'secret' not in str(caught[0].message)

    def test_blocked_login(self, monkeypatch):
        monkeypatch.setattr(FlightData.session, 'post', lambda **kwargs: CHALLENGE)
        with pytest.warns(FlightDataWarning, match='login: blocked by a Cloudflare'):
            assert FlightData().login('a@b.com', 'pw') is False


class TestDownload(object):

    FLIGHT = {'identification': {'id': '43197da5'},
              'time': {'scheduled': {'departure': 1798014000},
                       'real': {'departure': 1798015349}}}
    QUOTA = _Response(content=b'{"quotaLeft": 10}')

    @pytest.fixture
    def client(self):
        f = FlightData()
        f.AUTH_TOKEN = 'tok'
        return f

    def test_download(self, site, client, no_warning):
        site.serve(self.QUOTA, _Response(content=b'<?xml version="1.0"?><kml/>'))
        assert client.download_flight_track(self.FLIGHT).endswith(b'<kml/>')
        assert site.urls[1] == ('https://www.flightradar24.com/download/?flight=43197da5'
                                '&file=kml&trailLimit=0&history=1798014000')

    def test_history_provides_the_flight_id(self, site, client, no_warning):
        row = {'identification': {'id': '43197da5', 'row': 1, 'number': {'default': 'BA117'}},
               'airport': {'origin': {'id': 1942, 'name': 'x'}},
               'time': {'other': {'updated': 1}}}
        site.serve(_Response(content=json.dumps(
            {'result': {'response': {'data': [row]}}}).encode()))
        flight = client.get_history_by_flight_number('BA117')[0]
        assert flight['identification'] == {'id': '43197da5', 'number': {'default': 'BA117'}}
        assert flight['airport']['origin'] == {'name': 'x'}
        client.clear_last_request()

    def test_requires_login(self, site):
        with pytest.warns(FlightDataWarning, match='login is required'):
            assert FlightData().download_flight_track(self.FLIGHT) is None
        assert site.urls == []

    def test_quota_used_up(self, site, client):
        site.serve(_Response(content=b'{"quotaLeft": 0}'))
        with pytest.warns(FlightDataWarning, match='quota'):
            assert client.download_flight_track(self.FLIGHT) is None
        assert len(site.urls) == 1

    def test_flight_without_track(self, site, client):
        flight = dict(self.FLIGHT, identification={'number': {}})
        with pytest.warns(FlightDataWarning, match='no track'):
            assert client.download_flight_track(flight) is None
        assert site.urls == []

    def test_html_answer_is_not_a_track(self, site, client):
        site.serve(self.QUOTA, _Response(content=b'\n<!DOCTYPE html><html></html>'))
        with pytest.warns(FlightDataWarning, match='no csv file'):
            assert client.download_flight_track(self.FLIGHT, 'csv') is None

    def test_unknown_format(self, client):
        with pytest.raises(ValueError):
            client.download_flight_track(self.FLIGHT, 'gpx')


class TestProxy(object):

    def test_set_and_unset(self, monkeypatch):
        monkeypatch.setattr(FlightData.session, 'proxies', {})
        f = FlightData(proxy='http://localhost:3128')
        assert FlightData.session.proxies == {'all': 'http://localhost:3128'}
        f.set_proxy(None)
        assert FlightData.session.proxies == {}


class TestCountryNames(object):

    @pytest.mark.parametrize('raw, name, slug', [
        ('INDIA', 'India', 'india'),
        ('ISLE OF MAN', 'Isle of Man', 'isle-of-man'),
        ('GUINEA-BISSAU', 'Guinea-Bissau', 'guinea-bissau'),
        ('COCOS (KEELING) ISLANDS', 'Cocos (Keeling) Islands', 'cocos-keeling-islands'),
        ('VIRGIN ISLANDS US', 'Virgin Islands US', 'virgin-islands-us'),
        ('SAINT VINCENT AND THE GRENADINES', 'Saint Vincent and the Grenadines',
         'saint-vincent-and-the-grenadines'),
    ])
    def test_name_and_slug(self, raw, name, slug):
        assert country_name(raw) == name
        assert country_slug(name) == slug


# ---------------------------------------------------------------------------
# flightdata.FlightData - offline behaviour and monkeypatched I/O
# ---------------------------------------------------------------------------

class TestFlightDataState(object):

    def test_logout_resets_authentication(self):
        f = FlightData()
        f.AUTH_TOKEN = 'tok'
        assert f.is_authenticated() is True
        f.logout()
        assert f.is_authenticated() is False

    def test_fresh_instance_is_not_authenticated(self):
        assert FlightData().is_authenticated() is False

    def test_clear_last_request_resets_fr24_state(self):
        f = FlightData()
        f._fr24.timestamp = 'x'
        f._fr24.last_key = 'y'
        f.clear_last_request()
        assert f._fr24.timestamp == ''
        assert f._fr24.last_key == ''


class TestGetFlightForDate(object):

    def test_keeps_only_flights_matching_the_date(self, monkeypatch):
        f = FlightData()
        match = {'time': {'scheduled': {'arrival_date': '20210101'}}}
        nomatch = {'time': {'scheduled': {'arrival_date': '20991231'}}}
        monkeypatch.setattr(f, 'get_history_by_flight_number',
                            lambda flight_number: [match, nomatch])
        assert f.get_flight_for_date('AI101', '20210101') == [match]

    def test_matches_on_departure_date_too(self, monkeypatch):
        f = FlightData()
        dep = {'time': {'scheduled': {'departure_date': '20210101'}}}
        monkeypatch.setattr(f, 'get_history_by_flight_number',
                            lambda flight_number: [dep])
        assert f.get_flight_for_date('AI101', '20210101') == [dep]

    def test_returns_empty_when_nothing_matches(self, monkeypatch):
        f = FlightData()
        monkeypatch.setattr(f, 'get_history_by_flight_number',
                            lambda flight_number: [
                                {'time': {'scheduled': {'arrival_date': '19990101'}}}])
        assert f.get_flight_for_date('AI101', '20210101') == []


class TestGetAirportWeather(object):

    def test_adds_km_when_visibility_present(self, monkeypatch):
        f = FlightData()
        weather = {'sky': {'visibility': {'mi': '10'}}}
        monkeypatch.setattr(f._fr24, 'get_airport_weather', lambda url: weather)
        out = f.get_airport_weather('SIN')
        assert out['sky']['visibility']['km'] == 10 * 1.6094

    def test_no_km_when_visibility_is_none(self, monkeypatch):
        f = FlightData()
        weather = {'sky': {'visibility': {'mi': 'None'}}}
        monkeypatch.setattr(f._fr24, 'get_airport_weather', lambda url: weather)
        out = f.get_airport_weather('SIN')
        assert 'km' not in out['sky']['visibility']

    def test_missing_weather_structure_is_swallowed(self, monkeypatch):
        f = FlightData()
        monkeypatch.setattr(f._fr24, 'get_airport_weather', lambda url: [])
        # should not raise even though [] has no 'sky' key
        assert f.get_airport_weather('SIN') == []


class TestLogin(object):

    class _Resp(object):
        def __init__(self, status_code, content):
            self.status_code = status_code
            self.content = content

    def test_successful_login_sets_token(self, monkeypatch):
        f = FlightData()
        payload = b'{"userData": {"subscriptionKey": "secret-token"}}'
        monkeypatch.setattr(FlightData.session, 'post',
                            lambda **kw: self._Resp(200, payload))
        assert f.login('a@b.com', 'pw') is True
        assert f.AUTH_TOKEN == 'secret-token'
        f.logout()

    def test_non_200_returns_false(self, monkeypatch):
        f = FlightData()
        monkeypatch.setattr(FlightData.session, 'post',
                            lambda **kw: self._Resp(403, b''))
        assert f.login('a@b.com', 'pw') is False
        assert f.is_authenticated() is False

    def test_unexpected_shape_returns_false(self, monkeypatch):
        f = FlightData()
        monkeypatch.setattr(FlightData.session, 'post',
                            lambda **kw: self._Resp(200, b'{"unexpected": true}'))
        assert f.login('a@b.com', 'pw') is False
        assert f.is_authenticated() is False

    def test_network_error_returns_false(self, monkeypatch):
        f = FlightData()

        def _boom(**kw):
            raise ConnectionError('down')

        monkeypatch.setattr(FlightData.session, 'post', _boom)
        assert f.login('a@b.com', 'pw') is False


# ---------------------------------------------------------------------------
# conftest credential loader (offline)
# ---------------------------------------------------------------------------

class TestCredentialLoader(object):

    def test_env_vars_take_precedence(self, monkeypatch):
        monkeypatch.setenv('FR24_EMAIL', 'env@x.com')
        monkeypatch.setenv('FR24_PASSWORD', 'env-pw')
        assert conftest.load_credentials() == ('env@x.com', 'env-pw')

    def test_reads_key_value_env_file(self, tmp_path):
        env = tmp_path / '.env'
        env.write_text('email=a@b.com\npassword="secret"\n# a comment\n\n')
        values = conftest._read_env_file(str(env))
        assert values['email'] == 'a@b.com'
        assert values['password'] == 'secret'

    def test_missing_env_file_yields_empty(self, tmp_path):
        assert conftest._read_env_file(str(tmp_path / 'absent.env')) == {}
