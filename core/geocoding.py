"""
Forward geocoding service for SafePlace addresses.
Converts human-readable addresses to latitude/longitude coordinates using Nominatim.
"""
import requests
import hashlib
from datetime import datetime, timedelta
from django.core.cache import cache


# Nominatim rate limiting: 1 request per second max, but we'll be more conservative
# Cache results for 24 hours
CACHE_TIMEOUT = 86400  # 24 hours in seconds
RATE_LIMIT_KEY_PREFIX = 'geocode_rate_limit'


class GeocodingError(Exception):
    """Base exception for geocoding errors"""
    pass


class GeocodingRateLimitError(GeocodingError):
    """Raised when rate limit is exceeded"""
    pass


class GeocodingNotFoundError(GeocodingError):
    """Raised when address cannot be found"""
    pass


class GeocodingAmbiguousError(GeocodingError):
    """Raised when address is ambiguous (multiple results)"""
    pass


def _cache_key(address):
    """Generate cache key for address using hash to avoid invalid characters"""
    address_normalized = address.strip().lower()
    return f"geocode:{hashlib.md5(address_normalized.encode()).hexdigest()}"


def _check_rate_limit(user_id=None):
    """
    Check if geocoding request is allowed based on rate limit.
    Limit: 10 requests per minute per user (or global if no user)
    """
    key = f"{RATE_LIMIT_KEY_PREFIX}:{user_id or 'global'}"
    requests_count = cache.get(key, 0)
    
    # Ensure requests_count is an integer (handle None from mocked cache)
    if requests_count is None:
        requests_count = 0
    
    if requests_count >= 10:
        raise GeocodingRateLimitError("Rate limit exceeded: maximum 10 geocoding requests per minute")
    
    # Increment counter with 1 minute expiry
    cache.set(key, requests_count + 1, 60)


def forward_geocode(address, user_id=None):
    """
    Convert a human-readable address to latitude/longitude using Nominatim.
    
    Args:
        address: Human-readable address string (e.g., "Hari Nagar, New Delhi, 110064")
        user_id: Optional user ID for rate limiting
    
    Returns:
        dict: {
            'latitude': float,
            'longitude': float,
            'display_name': str,
            'provider': 'nominatim'
        }
    
    Raises:
        GeocodingRateLimitError: If rate limit exceeded
        GeocodingNotFoundError: If address not found
        GeocodingAmbiguousError: If multiple results found
        GeocodingError: For other geocoding failures
    """
    if not address or not address.strip():
        raise GeocodingError("Address cannot be empty")
    
    # Check cache first
    cache_key = _cache_key(address)
    cached_result = cache.get(cache_key)
    if cached_result:
        return cached_result
    
    # Check rate limit
    _check_rate_limit(user_id)
    
    try:
        response = requests.get(
            'https://nominatim.openstreetmap.org/search',
            params={
                'q': address,
                'format': 'json',
                'limit': 1,  # Get only the best match
                'addressdetails': 1,
            },
            headers={
                'User-Agent': 'SafeTravelSystem/1.0 (personal-safety-safe-travel-system)',
                'Accept-Language': 'en'
            },
            timeout=10,
        )
        
        if response.status_code == 429:
            raise GeocodingRateLimitError("Nominatim rate limit exceeded")
        
        if response.status_code != 200:
            raise GeocodingError(f"Geocoding service returned status {response.status_code}")
        
        data = response.json()
        
        if not data or len(data) == 0:
            raise GeocodingNotFoundError(f"Address not found: {address}")
        
        # Use the first (best) result
        result = data[0]
        
        lat = float(result.get('lat'))
        lon = float(result.get('lon'))
        display_name = result.get('display_name', address)
        
        if lat is None or lon is None:
            raise GeocodingError("Invalid coordinates returned from geocoding service")
        
        geocoded_result = {
            'latitude': lat,
            'longitude': lon,
            'display_name': display_name,
            'provider': 'nominatim'
        }
        
        # Cache the result
        cache.set(cache_key, geocoded_result, CACHE_TIMEOUT)
        
        return geocoded_result
        
    except requests.Timeout:
        raise GeocodingError("Geocoding request timed out")
    except requests.RequestException as e:
        raise GeocodingError(f"Geocoding request failed: {str(e)}")
    except (ValueError, KeyError) as e:
        raise GeocodingError(f"Invalid geocoding response: {str(e)}")
