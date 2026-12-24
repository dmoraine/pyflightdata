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

import json
import re
from datetime import datetime, timezone

from .common import ProcessorMixin, warn
from .json_helper import fltr

ROOT = 'https://www.flightradar24.com'
REG_BASE = 'https://api.flightradar24.com/common/v1/flight/list.json?query={0}&fetchBy=reg&page={2}&limit={3}&token={1}&timestamp={4}'
FLT_BASE = 'https://api.flightradar24.com/common/v1/flight/list.json?query={0}&fetchBy=flight&page={2}&limit={3}&token={1}&timestamp={4}'
AIRPORT_BASE = 'https://www.flightradar24.com/data/airports/{0}'
AIRPORT_DATA_BASE = 'https://api.flightradar24.com/common/v1/airport.json?code={0}&page={2}&limit={3}&token={1}'
AIRPORT_DATA_BASE_EARLIER = 'https://api.flightradar24.com/common/v1/airport.json?code={0}&plugin[]=&plugin-setting[schedule][mode]={5}&plugin-setting[schedule][timestamp]={4}&page={2}&limit={3}&token={1}'
AIRLINE_BASE = 'https://www.flightradar24.com/data/airlines/{0}'
AIRLINE_FLEET_BASE = 'https://www.flightradar24.com/data/airlines/{0}/fleet'
AIRLINE_FLT_BASE = 'https://www.flightradar24.com/v1/search/web/find?query={0}&limit={1}&type=schedule'
AIRPORT_ROUTE_BASE = 'https://www.flightradar24.com/data/airports/{0}/routes?to={1}'
IMAGE_BASE = 'https://www.flightradar24.com/aircrafts/images/?aircraft={0}'
DOWNLOAD_URL = 'https://www.flightradar24.com/download/?flight={0}&file={1}&trailLimit=0&history={2}'
DOWNLOAD_QUOTA_URL = 'https://www.flightradar24.com/download/check-quota?flight={0}'
LOGIN_URL = 'https://www.flightradar24.com/user/login'

LOGIN_REQUIRED = 'requires user login'


def country_slug(country):
    """Country name as found in the airports URLs: 'Myanmar (Burma)' -> 'myanmar-burma'"""
    return re.sub(r'[^a-z0-9]+', '-', country.lower()).strip('-')


def country_name(name):
    """Undo the upper case of the site: 'ISLE OF MAN' -> 'Isle of Man'"""
    name = re.sub(r'\b(And|Of|The)\b', lambda m: m.group().lower(), name.title())
    return re.sub(r'\bUs$', 'US', name)


class FR24(ProcessorMixin):

    FILTER_JSON_KEYS = ['hex', 'id', 'logo', 'row', 'icon']

    timestamp = ""
    last_key = ""

    # airport stats

    def filter_and_get_data(self, data):
        if data:
            res = data[0] or []
            return fltr(res, self.FILTER_JSON_KEYS)
        return []

    def get_airport_weather(self, url):
        data = self.get_raw_data_json(
            url, 'result.response.airport.pluginData.weather')
        return self.filter_and_get_data(data) or []

    def get_airport_stats(self, url):
        data = self.get_raw_data_json(
            url, 'result.response.airport.pluginData.details.stats')
        return self.filter_and_get_data(data) or []

    def get_airport_details(self, url):
        data = self.get_raw_data_json(
            url, 'result.response.airport.pluginData.details')
        return self.filter_and_get_data(data) or []

    def get_airport_reviews(self, url):
        data = self.get_raw_data_json(
            url, 'result.response.airport.pluginData.flightdiary')
        return self.filter_and_get_data(data) or []

    def get_airport_arrivals(self, url):
        data = self.get_raw_data_json(
            url, 'result.response.airport.pluginData.schedule.arrivals.data')
        return self.filter_and_get_data(data) or []

    def get_airport_departures(self, url):
        data = self.get_raw_data_json(
            url, 'result.response.airport.pluginData.schedule.departures.data')
        return self.filter_and_get_data(data) or []

    def get_airport_onground(self, url):
        data = self.get_raw_data_json(
            url, 'result.response.airport.pluginData.schedule.ground.data')
        return self.filter_and_get_data(data) or []

    def get_airport_metars_hist(self, url):
        data = self.get_raw_metars_hist(url)
        data = self.process_raw_metars_hist(data)
        return data

    def get_raw_metars_hist(self, url):
        return self.get_page_prop(url, 'Data/AirportWeather', 'weatherHistory') or []

    def process_raw_metars_hist(self, data):
        result = {}
        for entry in data:
            time = datetime.fromtimestamp(entry['timeUtc'], timezone.utc)
            result[time.strftime('%Y-%m-%d %H:%M:%S')] = entry['metar']
        return result

    # Handle all the flights data

    def get_raw_flight_data(self, url):
        data = self.get_raw_data_json(url, 'result.response.data')
        result = []
        for entry in (data[0] if data else None) or []:
            record = fltr(entry, self.FILTER_JSON_KEYS)
            if record:
                # The filter drops every internal id, but this one identifies
                # the flight when downloading its track.
                flight_id = (entry.get('identification') or {}).get('id')
                if flight_id:
                    record['identification']['id'] = flight_id
                result.append(record)
        return result

    def process_raw_flight_data(self, data, by_tail=False):
        # TODO check later if we need to parse this data - for now return full set
        l = len(data)
        self.timestamp = ""
        if l > 0: self.timestamp = data[l-1]['time']['other']['updated']
        return data

    def get_data(self, url, by_tail=False):
        data = self.get_raw_flight_data(url)
        return self.process_raw_flight_data(data, by_tail)

    # Handle getting countries

    def get_raw_country_data(self):
        return self.get_page_prop(
            AIRPORT_BASE.format(''), 'Data/Airports', 'airportsByCountry') or []

    def process_raw_country_data(self, data):
        return [{'country': country_name(entry['name']), 'airports': entry['total']}
                for entry in data]

    def get_countries_data(self):
        data = self.get_raw_country_data()
        return self.process_raw_country_data(data)

    # Handle getting the airports in a country

    def get_raw_airport_data(self, url):
        return self.get_page_prop(url, 'Data/AirportsByCountry', 'airports') or []

    def process_raw_airport_data(self, data):
        return [{key: entry[key] for key in ('name', 'city', 'iata', 'icao')}
                for entry in data]

    def get_airports_data(self, url):
        data = self.get_raw_airport_data(url)
        return self.process_raw_airport_data(data)

    # handle aircraft information
    def get_aircraft_data(self, url):
        data = self.get_raw_data_json(url, 'result.response.aircraftInfo')
        return self.filter_and_get_data(data) or []

    def get_aircraft_image_data(self, url):
        data = self.get_raw_data_json(url, 'result.response.aircraftImages')
        return self.filter_and_get_data(data) or []

    # Handle getting all the airlines

    def get_raw_airlines_data(self, url):
        return self.get_page_prop(url, 'Data/Airlines', 'airlines') or []

    def process_raw_airlines_data(self, data):
        result = []
        for entry in data:
            record = {
                'title': entry['name'],
                'airline-code': entry['url'].split('/')[-1],
                'callsign': ' / '.join(
                    code for code in (entry['iata'], entry['icao']) if code),
                'fleet-size': '{0} aircraft'.format(entry['aircraft'] or 0),
            }
            if entry['logoUrl']:
                record['img'] = entry['logoUrl']
            result.append(record)
        return result

    def get_airlines_data(self, url):
        data = self.get_raw_airlines_data(url)
        return self.process_raw_airlines_data(data)

    # Handle getting the fleet

    def get_raw_airline_fleet_data(self, url):
        fleet = self.get_page_prop(url, 'Data/AirlineFleet', 'fleet') or {}
        # The site groups the aircraft by family (A320neo, 777...)
        return [aircraft for family in fleet.get('families') or []
                for aircraft in family['aircraft']]

    def process_raw_airline_fleet_data(self, data, authenticated):
        result = []
        for entry in data:
            record = {'reg': entry['registration'], 'type': entry['type']}
            for key in ('msn', 'age'):
                # Also empty for accounts whose plan does not include them
                value = entry[key] if authenticated else None
                record[key] = LOGIN_REQUIRED if value is None else str(value)
            result.append(record)
        return result

    def get_airline_fleet_data(self, url, authenticated):
        data = self.get_raw_airline_fleet_data(url)
        return self.process_raw_airline_fleet_data(data, authenticated)

    # Handle getting the flights between two airports

    def get_raw_route_data(self, url):
        props = self.get_page_props(url, 'Data/AirportRoutes')
        if props is None:
            return None
        if not props.get('selectedAirport') or not props.get('schedule'):
            warn('{0}: no schedule for this destination, it is probably unknown '
                 'to flightradar24'.format(url))
            return None
        return props

    def process_raw_route_data(self, data):
        if not data:
            return []
        origin, destination = [
            {'name': airport['name'],
             'code': {'iata': airport['iata'], 'icao': airport['icao']}}
            for airport in (data['airport'], data['selectedAirport'])]
        result = []
        # The site gives one row per flight number with its departures by day;
        # return one record per departure, laid out like the other flights. What
        # the page does not tell is None, i.e. 'None' once filtered as elsewhere.
        for flight in data['schedule']['flights']:
            airline = flight['airline'] or {}
            # No departure at all may come as an empty list instead of a dict
            for departure in (flight['departures'] or {}).values():
                result.append({
                    'identification': {
                        'number': {'default': flight['flightNumber']},
                        'callsign': None},
                    'status': {'text': None},
                    'aircraft': {'model': {'code': departure['aircraft'], 'text': None}},
                    'airline': {
                        'name': airline.get('name'),
                        'code': {'iata': airline.get('iata'), 'icao': airline.get('icao')}},
                    'airport': {'origin': origin, 'destination': destination},
                    'time': {
                        'scheduled': {'departure': departure['time'], 'arrival': None},
                        'real': {'departure': None, 'arrival': None},
                        'estimated': {'departure': None, 'arrival': None}},
                })
        result.sort(key=lambda flight: flight['time']['scheduled']['departure'])
        return fltr(result, self.FILTER_JSON_KEYS) or []

    def get_route_data(self, url):
        data = self.get_raw_route_data(url)
        return self.process_raw_route_data(data)

    # Handle downloading the track of a flight

    def get_download_quota(self, flight_id):
        """Number of downloads left for the account, None if unavailable"""
        content = self.get_page_or_none(DOWNLOAD_QUOTA_URL.format(flight_id))
        if content is None:
            return None
        try:
            return int(json.loads(content)['quotaLeft'])
        except (ValueError, KeyError, TypeError):
            warn('download: could not read the quota of the account')
            return None

    def get_flight_track(self, flight, file_format):
        flight_id = flight['identification'].get('id')
        times = [flight['time'][kind]['departure'] for kind in ('scheduled', 'real')]
        times = [time for time in times if isinstance(time, int)]
        if not flight_id or not times:
            warn('download: this flight has no track (not departed yet, or canceled)')
            return None
        quota = self.get_download_quota(flight_id)
        if quota is None:
            return None
        if quota <= 0:
            warn('download: the quota of the account is used up')
            return None
        content = self.get_page_or_none(
            DOWNLOAD_URL.format(flight_id, file_format, min(times)))
        # Failures are served as regular HTML pages
        if content is not None and (
                not content or content.lstrip()[:9].lower() in (b'<!doctype', b'<html')):
            warn('download: no {0} file available for flight {1}'.format(
                file_format, flight_id))
            return None
        return content

    # Handle getting the all the flights

    def get_airline_flight_data(self, url):
        data = self.get_raw_data_json(url, 'results')
        return self.filter_and_get_data(data) or []

    def check_last_key(self,key):
        if self.last_key != key:
            self.timestamp = ""
        self.last_key = key
