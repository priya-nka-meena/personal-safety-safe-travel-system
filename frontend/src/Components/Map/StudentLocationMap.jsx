import React, { useEffect, useState } from 'react';
import { MapContainer, TileLayer, Marker, Popup, Circle, useMap } from 'react-leaflet';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

// Fix for default marker icons in React Leaflet
delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon-2x.png',
  iconUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon.png',
  shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
});

// Custom icons
const studentIcon = new L.Icon({
  iconUrl: 'https://raw.githubusercontent.com/pointhi/leaflet-color-markers/master/img/marker-icon-2x-blue.png',
  shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
  iconSize: [25, 41],
  iconAnchor: [12, 41],
  popupAnchor: [1, -34],
  shadowSize: [41, 41]
});

const safePlaceIcon = new L.Icon({
  iconUrl: 'https://raw.githubusercontent.com/pointhi/leaflet-color-markers/master/img/marker-icon-2x-green.png',
  shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
  iconSize: [25, 41],
  iconAnchor: [12, 41],
  popupAnchor: [1, -34],
  shadowSize: [41, 41]
});

// Component to auto-fit map bounds
function MapBounds({ markers }) {
  const map = useMap();
  
  useEffect(() => {
    if (markers && markers.length > 0) {
      const bounds = L.latLngBounds(markers);
      map.fitBounds(bounds, { padding: [50, 50], maxZoom: 15 });
    }
  }, [markers, map]);
  
  return null;
}

const StudentLocationMap = ({ 
  studentLocation = null, 
  safePlaces = [],
  height = '200px',
  isStale = false,
  lastUpdated = null,
  locationStatus = null,
  currentSafePlace = null
}) => {
  const [mapKey, setMapKey] = useState(0);
  const [isFullscreen, setIsFullscreen] = useState(false);

  // Force map re-render when locations change
  useEffect(() => {
    setMapKey(prev => prev + 1);
  }, [studentLocation?.latitude, studentLocation?.longitude, safePlaces.length]);

  // Build marker array for bounds
  const markers = [];
  if (studentLocation) {
    markers.push([studentLocation.latitude, studentLocation.longitude]);
  }
  safePlaces.forEach(place => {
    if (place.latitude && place.longitude) {
      markers.push([parseFloat(place.latitude), parseFloat(place.longitude)]);
    }
  });

  // If no markers available, show empty state
  if (markers.length === 0) {
    return (
      <div 
        style={{ 
          height, 
          width: '100%', 
          borderRadius: '8px', 
          overflow: 'hidden',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: '#f8f9fa',
          border: '1px solid #dee2e6'
        }}
      >
        <div className="text-muted text-center p-3">
          <small>No location or safe places to display</small>
        </div>
      </div>
    );
  }

  // Determine center point
  let center = [0, 0];
  if (studentLocation) {
    center = [studentLocation.latitude, studentLocation.longitude];
  } else if (safePlaces.length > 0 && safePlaces[0].latitude && safePlaces[0].longitude) {
    center = [parseFloat(safePlaces[0].latitude), parseFloat(safePlaces[0].longitude)];
  }

  const mapHeight = isFullscreen ? '100vh' : height;

  return (
    <div style={{ position: 'relative' }}>
      {/* Fullscreen toggle button */}
      <button
        type="button"
        className="btn btn-sm btn-outline-secondary position-absolute"
        style={{ top: '10px', right: '10px', zIndex: 1000 }}
        onClick={() => setIsFullscreen(!isFullscreen)}
      >
        {isFullscreen ? '✕ Exit Fullscreen' : '⛶ Fullscreen'}
      </button>

      <div 
        style={{ 
          height: mapHeight, 
          width: '100%', 
          borderRadius: isFullscreen ? '0' : '8px', 
          overflow: 'hidden',
          position: isFullscreen ? 'fixed' : 'relative',
          top: isFullscreen ? 0 : 'auto',
          left: isFullscreen ? 0 : 'auto',
          zIndex: isFullscreen ? 9999 : 'auto',
          backgroundColor: '#fff'
        }}
      >
        <MapContainer
          key={mapKey}
          center={center}
          zoom={13}
          style={{ height: '100%', width: '100%' }}
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          
          {studentLocation && (
            <Marker 
              position={[studentLocation.latitude, studentLocation.longitude]} 
              icon={studentIcon}
            >
              <Popup>
                <div>
                  <strong>🎓 Student Location</strong><br />
                  Lat: {studentLocation.latitude.toFixed(6)}<br />
                  Lng: {studentLocation.longitude.toFixed(6)}<br />
                  {locationStatus && (
                    <div className="mt-1">
                      <strong>Status:</strong> {locationStatus}
                    </div>
                  )}
                  {currentSafePlace && (
                    <div className="mt-1">
                      <strong>Safe Place:</strong> {currentSafePlace.name}
                    </div>
                  )}
                  {lastUpdated && (
                    <small className="text-muted">
                      Last updated: {new Date(lastUpdated).toLocaleString()}
                    </small>
                  )}
                  {isStale && (
                    <div className="text-warning mt-1">⚠️ Location data is stale</div>
                  )}
                </div>
              </Popup>
            </Marker>
          )}
          
          {safePlaces.map((place) => {
            const isCurrentPlace = currentSafePlace && currentSafePlace.id === place.id;
            return (
              <React.Fragment key={place.id}>
                <Marker 
                  position={[parseFloat(place.latitude), parseFloat(place.longitude)]} 
                  icon={safePlaceIcon}
                >
                  <Popup>
                    <div>
                      <strong>📍 {place.name}</strong><br />
                      {place.address}<br />
                      Radius: {place.radius_meters}m
                      {isCurrentPlace && (
                        <div className="text-success mt-1">✓ Current safe place</div>
                      )}
                    </div>
                  </Popup>
                </Marker>
                <Circle
                  center={[parseFloat(place.latitude), parseFloat(place.longitude)]}
                  radius={place.radius_meters}
                  pathOptions={{
                    color: isCurrentPlace ? '#3b82f6' : '#22c55e',
                    fillColor: isCurrentPlace ? '#3b82f6' : '#22c55e',
                    fillOpacity: isCurrentPlace ? 0.2 : 0.1,
                    weight: isCurrentPlace ? 3 : 2
                  }}
                />
              </React.Fragment>
            );
          })}
          
          <MapBounds markers={markers} />
        </MapContainer>
      </div>
    </div>
  );
};

export default StudentLocationMap;
