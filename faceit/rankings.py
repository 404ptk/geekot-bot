"""Optional country and regional positions from the FACEIT Data API."""
import logging

import requests

logger = logging.getLogger(__name__)


def get_player_ranking(player_id, region, api_key, country=None):
    if not player_id or not region or not api_key:
        return None
    params = {'limit': 1}
    if country:
        params['country'] = country.lower()
    try:
        response = requests.get(
            f'https://open.faceit.com/data/v4/rankings/games/cs2/regions/{region}/players/{player_id}',
            headers={'Authorization': f'Bearer {api_key}'}, params=params, timeout=10,
        )
        if response.status_code != 200:
            logger.warning('FACEIT ranking unavailable: status=%s country=%s', response.status_code, country)
            return None
        position = response.json().get('position')
        return position if type(position) is int and position > 0 else None
    except (requests.RequestException, ValueError, AttributeError):
        logger.warning('Cannot read FACEIT ranking for country=%s', country)
        return None
