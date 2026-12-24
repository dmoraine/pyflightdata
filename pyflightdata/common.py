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
import time
import warnings

from bs4 import BeautifulSoup
from jsonpath_rw import parse
# flightradar24 is fronted by Cloudflare, which blocks the default TLS/HTTP2
# fingerprint of the standard ``requests`` library (every call gets a 403
# "Just a moment..." challenge page). curl_cffi mimics a real Chrome TLS
# fingerprint so the requests pass through. Its Session API is a drop-in
# replacement for requests.Session.
from curl_cffi.requests import Session


# Statuses worth a second attempt. Cloudflare challenges (403) and missing pages
# (404) are not: asking again gets the same answer.
RETRY_STATUSES = (429, 500, 502, 503, 504)
RETRY_DELAY = 10


class FlightDataWarning(UserWarning):
    """flightradar24 could not be reached, or answered something unexpected.

    The API returns empty results in those cases; this warning is what tells
    them apart from a genuine absence of data. To get an exception instead::

        import warnings
        from pyflightdata import FlightDataWarning
        warnings.simplefilter('error', FlightDataWarning)
    """


def warn(message):
    warnings.warn(message, FlightDataWarning, stacklevel=3)


def is_cloudflare_challenge(response):
    headers = getattr(response, 'headers', None) or {}
    return headers.get('cf-mitigated') == 'challenge'


def describe_failure(response):
    if is_cloudflare_challenge(response):
        return 'blocked by a Cloudflare challenge (HTTP {0})'.format(response.status_code)
    return 'HTTP {0}'.format(response.status_code)


def strip_query(url):
    # Query strings carry the subscription token: keep them out of messages.
    return url.split('?')[0]


class FlightMixin(object):

    session = Session(impersonate="chrome")
    AUTH_TOKEN = ''


class ProcessorMixin(object):

    def json_loads_byteified(self, json_text):
        if type(json_text) == bytes:
            json_text = json_text.decode('utf-8')
        return self._byteify(
            json.loads(json_text, object_hook=self._byteify),
            ignore_dicts=False
        )

    def _byteify(self, data, ignore_dicts=False):
        # if this is a unicode string, return its string representation
        if isinstance(data, str):
            return self.encode_and_get(data)
        # if this is a list of values, return list of byteified values
        if isinstance(data, list):
            return [self._byteify(item, ignore_dicts=True) for item in data]
        # if this is a dictionary, return dictionary of byteified keys and values
        # but only if we haven't already byteified it
        if isinstance(data, dict) and not ignore_dicts:
            return {
                self._byteify(key, ignore_dicts=False): self._byteify(value, ignore_dicts=False)
                for key, value in data.items()
                }

        # if it's anything else, return it in its original form
        return data

    def put_to_page(self, url, params):
        try:
            # Let curl_cffi set browser-consistent headers (incl. User-Agent)
            # so they match the impersonated Chrome TLS fingerprint.
            headers = {
                'Method': 'POST',
                'Origin': 'https://www.flightradar24.com',
                'Referer': 'https://www.flightradar24.com'
            }
            result = FlightMixin.session.put(
                url, headers=headers, params=params)
        except:
            return None
        return self.json_loads_byteified(result.content) if result.status_code == 200 else None

    def get_page_or_none(self, url):
        headers = {
            'Origin': 'https://www.flightradar24.com',
            'Referer': 'https://www.flightradar24.com'
        }
        try:
            result = FlightMixin.session.get(url, headers=headers)
            if result.status_code in RETRY_STATUSES:
                time.sleep(RETRY_DELAY)
                result = FlightMixin.session.get(url, headers=headers)
        except Exception as error:
            # Only the type: curl error messages can quote the full URL.
            warn('{0}: request failed ({1})'.format(
                strip_query(url), type(error).__name__))
            return None
        if result.status_code != 200:
            warn('{0}: {1}'.format(strip_query(url), describe_failure(result)))
            return None
        return result.content

    def get_soup_or_none(self, content):
        try:
            return BeautifulSoup(content, "lxml", from_encoding='utf-8')
        except Exception:
            return None

    def get_page_props(self, url, component):
        """Return the data behind one of flightradar24's /data/ pages.

        These pages are rendered by Inertia.js: the HTML is an empty shell whose
        ``data-page`` attribute holds, as JSON, the name of the page component
        and the ``props`` (the actual data) it displays.

        Args:
            url (str): The page to fetch
            component (str): The component expected, e.g. ``Data/AirlineFleet``.
                For a country, airport or airline it does not know, the site
                redirects to a generic listing, i.e. to another component.

        Returns:
            dict: The props, or None (after a FlightDataWarning) if unavailable
        """
        content = self.get_page_or_none(url)
        if not content:
            return None
        soup = self.get_soup_or_none(content)
        node = soup.find(attrs={'data-page': True}) if soup else None
        try:
            page = json.loads(node['data-page'])
            served, props = page['component'], page['props']
        except (TypeError, KeyError, ValueError):
            warn('{0}: no page data found, flightradar24 probably changed its '
                 'page format'.format(strip_query(url)))
            return None
        if served != component:
            warn('{0}: got page {1} instead of {2}, the country, airport or '
                 'airline is probably unknown to flightradar24'.format(
                     strip_query(url), served, component))
            return None
        return props

    def get_page_prop(self, url, component, name):
        """Return a single prop of a page, see ``get_page_props``."""
        props = self.get_page_props(url, component)
        if props is None:
            return None
        if name not in props:
            warn('{0}: {1!r} is missing from the page data, flightradar24 '
                 'probably changed its page format'.format(strip_query(url), name))
            return None
        return props[name]

    def get_raw_data_json(self, url, path):
        content = self.get_page_or_none(url)
        if content:
            try:
                content_json = self.json_loads_byteified(content)
                expr = parse(path)
                return [match.value for match in expr.find(content_json)]
            except:
                pass

    def encode_and_get(self, string):
        return string.encode('unicode-escape').replace(b'\\xa0', b' ').decode('utf-8')
