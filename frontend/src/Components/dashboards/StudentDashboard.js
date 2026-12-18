import { useState, useEffect, useRef } from "react";
import AppNavbar from "../common/AppNavbar";
import StatusBadge from "../common/StatusBadge";
import {
  startTravelSession,
  stopTravelSession,
  updateStudentLocation,
  sendSOSAlert,
  cancelSOSAlert,
  getSOSAlerts,
  getTravelStatus,
  getCurrentUser,
  formatApiError,
  updateStudentPrivacySettings,
} from "../../services/api";
import LocationName from "../common/LocationName";
import "../Dashboard.css";

const LOCATION_SEND_EVERY_MS = 5000;

function getCurrentPositionOnce(options) {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("Geolocation is not supported by your browser."));
      return;
    }
    navigator.geolocation.getCurrentPosition(resolve, reject, {
      enableHighAccuracy: true,
      timeout: 15000,
      maximumAge: 0,
      ...options,
    });
  });
}

const StudentDashboard = () => {
  const [isTraveling, setIsTraveling] = useState(false);
  const [currentLocation, setCurrentLocation] = useState(null);
  const [locationError, setLocationError] = useState("");
  const [loading, setLoading] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [statusVariant, setStatusVariant] = useState("success");
  const [lastSentAt, setLastSentAt] = useState(null);
  const [sessionStartedAt, setSessionStartedAt] = useState(null);
  const [sosLoading, setSosLoading] = useState(false);
  const [sosSuccess, setSosSuccess] = useState("");
  const [activeSOS, setActiveSOS] = useState(null);
  const [inviteCode, setInviteCode] = useState("");
  const [studentId, setStudentId] = useState(null);
  const [linkedParentsCount, setLinkedParentsCount] = useState(0);
  const [locationUpdateError, setLocationUpdateError] = useState("");

  // Phase 6: Privacy settings state
  const [locationSharingPaused, setLocationSharingPaused] = useState(false);
  const [autoJourneyEnabled, setAutoJourneyEnabled] = useState(false);
  const [privacyLoading, setPrivacyLoading] = useState(false);
  const [privacyError, setPrivacyError] = useState("");

  // Phase 2: Safety status and journey mode state
  const [zoneState, setZoneState] = useState(null);
  const [journeyCreationMode, setJourneyCreationMode] = useState(null);
  const [isAutoTracking, setIsAutoTracking] = useState(false);

  const watchIdRef = useRef(null);
  const lastSendRef = useRef(0);
  const travelingRef = useRef(false);
  const autoTrackingRef = useRef(false);

  useEffect(() => {
    return () => {
      if (watchIdRef.current !== null) {
        navigator.geolocation.clearWatch(watchIdRef.current);
      }
    };
  }, []);

  const setFriendlyGeoError = (err) => {
    if (!err) {
      setLocationError("Unable to access location.");
      return;
    }
    if (err.code === 1) {
      setLocationError(
        "Location permission denied. Enable location in your browser settings to track travel and send SOS."
      );
    } else if (err.code === 2) {
      setLocationError("Location unavailable. Check GPS or network and try again.");
    } else if (err.code === 3) {
      setLocationError("Location request timed out. Try again.");
    } else {
      setLocationError(err.message || "Unable to access location.");
    }
  };

  const startLocationTracking = () => {
    if (!navigator.geolocation) {
      setLocationError("Geolocation is not supported by your browser.");
      return;
    }

    // Prevent duplicate watchers
    if (watchIdRef.current !== null) {
      return;
    }

    watchIdRef.current = navigator.geolocation.watchPosition(
      async (position) => {
        const latitude = Number(position.coords.latitude.toFixed(6));
        const longitude = Number(position.coords.longitude.toFixed(6));
        const accuracyMeters = position.coords.accuracy;

        setCurrentLocation({ latitude, longitude });
        setLocationError("");

        const now = Date.now();
        // Send GPS updates if either manual tracking OR automatic tracking is active
        if (!travelingRef.current && !autoTrackingRef.current) return;
        if (now - lastSendRef.current < LOCATION_SEND_EVERY_MS) return;

        lastSendRef.current = now;
        try {
          const response = await updateStudentLocation(latitude, longitude, accuracyMeters);
          setLastSentAt(new Date());
          setLocationUpdateError("");
          if (response.zone_state) {
            setZoneState(response.zone_state);
          }
        } catch (e) {
          setLocationUpdateError(formatApiError(e));
        }
      },
      (err) => setFriendlyGeoError(err),
      {
        enableHighAccuracy: true,
        timeout: 15000,
        maximumAge: 0,
      }
    );
  };

  const stopLocationTracking = () => {
    if (watchIdRef.current !== null) {
      navigator.geolocation.clearWatch(watchIdRef.current);
      watchIdRef.current = null;
    }
  };

  const resumeActiveSession = async (startedAt) => {
    travelingRef.current = true;
    setIsTraveling(true);
    setSessionStartedAt(startedAt ? new Date(startedAt) : new Date());
    try {
      await getCurrentPositionOnce();
    } catch (geoErr) {
      setFriendlyGeoError(geoErr);
    }
    startLocationTracking();
  };

  // Phase 2: Automatic GPS tracking based on privacy settings
  useEffect(() => {
    const shouldAutoTrack = autoJourneyEnabled && !locationSharingPaused;
    autoTrackingRef.current = shouldAutoTrack;
    setIsAutoTracking(shouldAutoTrack);

    if (shouldAutoTrack) {
      // Start GPS tracking for automatic journey detection
      if (watchIdRef.current === null) {
        try {
          getCurrentPositionOnce().catch(setFriendlyGeoError);
          startLocationTracking();
        } catch (err) {
          setFriendlyGeoError(err);
        }
      }
    } else {
      // Stop automatic GPS tracking if no manual session is active
      if (!travelingRef.current) {
        stopLocationTracking();
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoJourneyEnabled, locationSharingPaused]);

  // Phase 2: Periodic polling for automatic journey synchronization
  useEffect(() => {
    if (!autoJourneyEnabled) return;

    const pollInterval = setInterval(async () => {
      try {
        const travel = await getTravelStatus();
        if (travel?.travel_active) {
          // Check if this is a new automatic session
          if (!isTraveling && travel.creation_mode === 'AUTOMATIC') {
            travelingRef.current = true;
            setIsTraveling(true);
            setJourneyCreationMode(travel.creation_mode);
            setSessionStartedAt(travel.session_started_at ? new Date(travel.session_started_at) : new Date());
            const loc = travel.latest_location;
            if (loc) {
              setCurrentLocation({
                latitude: loc.latitude,
                longitude: loc.longitude,
              });
              setLastSentAt(new Date(loc.timestamp));
            }
          }
        } else {
          // Automatic session ended by backend
          if (isTraveling && journeyCreationMode === 'AUTOMATIC') {
            travelingRef.current = false;
            setIsTraveling(false);
            setJourneyCreationMode(null);
            setSessionStartedAt(null);
          }
        }
      } catch (err) {
        // Ignore polling errors
      }
    }, 10000); // Poll every 10 seconds

    return () => clearInterval(pollInterval);
  }, [autoJourneyEnabled, isTraveling, journeyCreationMode]);

  useEffect(() => {
    let cancelled = false;

    (async () => {
      try {
        const [me, travel, alerts] = await Promise.all([getCurrentUser(), getTravelStatus(), getSOSAlerts()]);

        if (cancelled) return;

        if (me?.invite_code) setInviteCode(me.invite_code);
        if (me?.user_id) setStudentId(me.user_id);
        if (me?.linked_parents_count != null) setLinkedParentsCount(me.linked_parents_count);

        // Phase 6: Load privacy settings from auth_me response
        if (me?.location_sharing_paused !== undefined) setLocationSharingPaused(me.location_sharing_paused);
        if (me?.auto_journey_enabled !== undefined) setAutoJourneyEnabled(me.auto_journey_enabled);

        // Check for active SOS
        const active = alerts.find(a => a.status === 'ACTIVE');
        setActiveSOS(active || null);

        if (travel?.travel_active) {
          const loc = travel.latest_location;
          if (loc) {
            setCurrentLocation({
              latitude: loc.latitude,
              longitude: loc.longitude,
            });
            setLastSentAt(new Date(loc.timestamp));
          }
          // Phase 2: Capture journey creation mode
          if (travel.creation_mode) {
            setJourneyCreationMode(travel.creation_mode);
          }
          await resumeActiveSession(travel.session_started_at);
        }
      } catch {
        // Session validation handled globally; ignore load errors here.
      }
    })();

    return () => {
      cancelled = true;
    };
    // Restore active travel session once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleStartTravel = async () => {
    setLoading(true);
    setStatusMessage("");
    setLocationError("");
    setLocationUpdateError("");

    try {
      try {
        const pos = await getCurrentPositionOnce();
        const latitude = Number(pos.coords.latitude.toFixed(6));
        const longitude = Number(pos.coords.longitude.toFixed(6));
        setCurrentLocation({ latitude, longitude });
        setLocationError("");
      } catch (geoErr) {
        setFriendlyGeoError(geoErr);
        setStatusVariant("danger");
        setStatusMessage("Location permission is required to start travel.");
        return;
      }

      const response = await startTravelSession(
        currentLocation.latitude,
        currentLocation.longitude
      );

      if (response.success) {
        travelingRef.current = true;
        setIsTraveling(true);
        setSessionStartedAt(new Date());
        setStatusVariant("success");
        startLocationTracking();
        setStatusMessage("Travel session is active. Location updates are sent every few seconds.");
      } else {
        setStatusVariant("warning");
        setStatusMessage(response.message || "Failed to start travel session");
      }
    } catch (error) {
      const data = error.response?.data ?? error;
      if (data?.session_id || data?.message?.includes("already exists")) {
        setStatusVariant("info");
        setStatusMessage("Resuming your active travel session.");
        await resumeActiveSession();
      } else {
        setStatusVariant("danger");
        setStatusMessage(formatApiError(error));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleStopTravel = async () => {
    setLoading(true);
    setStatusMessage("");
    setLocationUpdateError("");

    try {
      const response = await stopTravelSession();

      if (response.success) {
        travelingRef.current = false;
        setIsTraveling(false);
        setSessionStartedAt(null);
        setLastSentAt(null);
        if (watchIdRef.current !== null) {
          navigator.geolocation.clearWatch(watchIdRef.current);
          watchIdRef.current = null;
        }
        setStatusVariant("success");
        setStatusMessage("Travel session stopped.");
      } else {
        setStatusVariant("warning");
        setStatusMessage(response.message || "Failed to stop travel session");
      }
    } catch (error) {
      const data = error.response?.data ?? error;
      if (error.response?.status === 404 || data?.message?.includes("No active")) {
        travelingRef.current = false;
        setIsTraveling(false);
        setSessionStartedAt(null);
        if (watchIdRef.current !== null) {
          navigator.geolocation.clearWatch(watchIdRef.current);
          watchIdRef.current = null;
        }
        setStatusVariant("warning");
        setStatusMessage("No active travel session found.");
      } else {
        setStatusVariant("danger");
        setStatusMessage(formatApiError(error));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleSendSOS = async () => {
    setSosSuccess("");
    setSosLoading(true);
    setStatusMessage("");

    try {
      let lat = currentLocation?.latitude;
      let lng = currentLocation?.longitude;

      if (lat == null || lng == null) {
        const pos = await getCurrentPositionOnce();
        lat = Number(pos.coords.latitude.toFixed(6));
        lng = Number(pos.coords.longitude.toFixed(6));
        setCurrentLocation({ latitude: lat, longitude: lng });
        setLocationError("");
      }

      const locationDescription = `Lat: ${Number(lat).toFixed(6)}, Lng: ${Number(lng).toFixed(6)}`;
      const response = await sendSOSAlert(
        locationDescription,
        lat,
        lng,
        "Emergency SOS — student needs immediate assistance"
      );

      if (response?.id) {
        setSosSuccess("SOS alert sent. Your contacts and monitors have been notified.");
        setStatusVariant("success");
        setStatusMessage("SOS delivered successfully.");
        setActiveSOS(response);
      } else {
        setStatusVariant("warning");
        setStatusMessage("SOS response was unexpected. Please try again or call emergency services.");
      }
    } catch (error) {
      if (error?.code === 1) {
        setLocationError(
          "Location is required for SOS. Allow location access, then try again."
        );
        setStatusVariant("danger");
        setStatusMessage("SOS failed — location permission required.");
      } else {
        setStatusVariant("danger");
        setStatusMessage(formatApiError(error));
      }
    } finally {
      setSosLoading(false);
    }
  };

  const handleCancelSOS = async () => {
    if (!activeSOS) return;

    setSosLoading(true);
    try {
      await cancelSOSAlert(activeSOS.id);
      setActiveSOS(null);
      setStatusVariant("success");
      setStatusMessage("SOS alert cancelled successfully.");
      setSosSuccess("");
    } catch (error) {
      setStatusVariant("danger");
      setStatusMessage(formatApiError(error));
    } finally {
      setSosLoading(false);
    }
  };

  // Phase 6: Privacy settings handlers
  const handleToggleLocationSharing = async () => {
    setPrivacyLoading(true);
    setPrivacyError("");
    setStatusMessage("");

    try {
      const newValue = !locationSharingPaused;
      const response = await updateStudentPrivacySettings(newValue, autoJourneyEnabled);

      if (response.success !== false) {
        setLocationSharingPaused(response.location_sharing_paused);
        setStatusVariant("success");
        setStatusMessage(newValue
          ? "Location sharing paused. Your location is now hidden from parents."
          : "Location sharing resumed. Your location is now visible to parents.");
      } else {
        setPrivacyError(response.message || "Failed to update location sharing setting");
        setStatusVariant("danger");
        setStatusMessage(response.message || "Failed to update location sharing setting");
      }
    } catch (error) {
      setPrivacyError(formatApiError(error));
      setStatusVariant("danger");
      setStatusMessage(formatApiError(error));
    } finally {
      setPrivacyLoading(false);
    }
  };

  const handleToggleAutoJourney = async () => {
    setPrivacyLoading(true);
    setPrivacyError("");
    setStatusMessage("");

    try {
      const newValue = !autoJourneyEnabled;
      const response = await updateStudentPrivacySettings(locationSharingPaused, newValue);

      if (response.success !== false) {
        setAutoJourneyEnabled(response.auto_journey_enabled);
        setStatusVariant("success");
        setStatusMessage(newValue
          ? "Automatic journey detection enabled. Journeys will be tracked automatically."
          : "Automatic journey detection disabled. Manual tracking remains available.");
      } else {
        setPrivacyError(response.message || "Failed to update automatic journey setting");
        setStatusVariant("danger");
        setStatusMessage(response.message || "Failed to update automatic journey setting");
      }
    } catch (error) {
      setPrivacyError(formatApiError(error));
      setStatusVariant("danger");
      setStatusMessage(formatApiError(error));
    } finally {
      setPrivacyLoading(false);
    }
  };

  const alertClass =
    statusVariant === "success"
      ? "alert-success"
      : statusVariant === "danger"
        ? "alert-danger"
        : statusVariant === "warning"
          ? "alert-warning"
          : "alert-info";

  // Phase 2: Determine safety status
  const getSafetyStatus = () => {
    if (locationSharingPaused) {
      return { status: 'paused', label: 'Sharing Paused', icon: '⏸️' };
    }
    if (isTraveling) {
      return { status: 'traveling', label: 'Traveling', icon: '🚗' };
    }
    if (zoneState?.zone_status === 'INSIDE') {
      return { status: 'safe', label: zoneState.safe_place_name || 'Inside Safe Zone', icon: '🏠' };
    }
    if (zoneState?.zone_status === 'OUTSIDE') {
      return { status: 'outside', label: 'Outside Safe Zone', icon: '⚠️' };
    }
    if (zoneState?.zone_status === 'UNKNOWN') {
      return { status: 'unavailable', label: 'Location Unavailable', icon: '❓' };
    }
    return { status: 'unavailable', label: 'Location Unavailable', icon: '❓' };
  };

  const safetyStatus = getSafetyStatus();

  return (
    <div className="dashboard-container">
      <AppNavbar
        title="Student Dashboard"
        subtitle="Safe travel session and live location"
      />

      <div className="container py-4">
        {statusMessage && (
          <div
            className={`alert ${alertClass} alert-dismissible fade show`}
            role="alert"
          >
            {statusMessage}
            <button
              type="button"
              className="btn-close"
              aria-label="Close"
              onClick={() => setStatusMessage("")}
            />
          </div>
        )}

        {locationError && (
          <div className="alert alert-danger alert-dismissible fade show" role="alert">
            {locationError}
            <button
              type="button"
              className="btn-close"
              aria-label="Close"
              onClick={() => setLocationError("")}
            />
          </div>
        )}

        {locationUpdateError && (
          <div className="alert alert-warning alert-dismissible fade show" role="alert">
            {locationUpdateError}
            <button
              type="button"
              className="btn-close"
              aria-label="Close"
              onClick={() => setLocationUpdateError("")}
            />
          </div>
        )}

        {privacyError && (
          <div className="alert alert-danger alert-dismissible fade show" role="alert">
            {privacyError}
            <button
              type="button"
              className="btn-close"
              aria-label="Close"
              onClick={() => setPrivacyError("")}
            />
          </div>
        )}

        <div className="row g-4">
          <div className="col-12 col-lg-4">
            <div className="card shadow h-100 border-0">
              <div className="card-header bg-white border-bottom">
                <h5 className="mb-0 text-primary">Live position</h5>
              </div>
              <div className="card-body">
                <p className="mb-2">
                  <span className="text-muted small d-block">Safety status</span>
                  <StatusBadge
                    status={safetyStatus.status}
                    label={safetyStatus.label}
                    icon={safetyStatus.icon}
                  />
                </p>
                <p className="mb-2">
                  <span className="text-muted small d-block">GPS tracking</span>
                  <span className={`badge ${isAutoTracking ? "bg-info" : "bg-secondary"} fs-6`}>
                    {isAutoTracking ? "📍 Automatic" : "Off"}
                  </span>
                </p>
                <p className="mb-2">
                  <span className="text-muted small d-block">Travel status</span>
                  <span className={`badge ${isTraveling ? "bg-success" : "bg-secondary"} fs-6`}>
                    {isTraveling ? "ACTIVE" : "INACTIVE"}
                  </span>
                </p>
                {isTraveling && journeyCreationMode && (
                  <p className="mb-2">
                    <span className="text-muted small d-block">Journey type</span>
                    <span className={`badge ${journeyCreationMode === 'AUTOMATIC' ? 'bg-info' : 'bg-secondary'}`}>
                      {journeyCreationMode === 'AUTOMATIC' ? '🔄 Automatic' : '✋ Manual'}
                    </span>
                  </p>
                )}
                <hr />
                <div className="row g-2">
                  <div className="col-12">
                    <div className="text-muted small">Current location</div>
                    <div className="fw-semibold">
                      {currentLocation ? (
                        <LocationName
                          latitude={currentLocation.latitude}
                          longitude={currentLocation.longitude}
                        />
                      ) : (
                        "—"
                      )}
                    </div>
                  </div>
                  <div className="col-12">
                    <div className="text-muted small">Last updated</div>
                    <div className="fw-semibold">
                      {lastSentAt ? lastSentAt.toLocaleTimeString() : "—"}
                    </div>
                  </div>
                  {isTraveling && sessionStartedAt ? (
                    <div className="col-12">
                      <div className="text-muted small">Session started</div>
                      <div className="fw-semibold">{sessionStartedAt.toLocaleString()}</div>
                    </div>
                  ) : null}
                </div>
              </div>
            </div>
          </div>

          <div className="col-12 col-lg-4">
            <div className="card shadow h-100 border-0">
              <div className="card-header bg-primary text-white">
                <h5 className="mb-0">Travel session</h5>
              </div>
              <div className="card-body d-flex flex-column">
                {isAutoTracking && (
                  <div className="mb-3">
                    <div className="alert alert-info small mb-0">
                      <strong>Automatic detection enabled:</strong> Journeys start and stop automatically when you exit or enter safe zones. Manual controls below are optional.
                    </div>
                  </div>
                )}
                {isTraveling && journeyCreationMode && (
                  <div className="mb-3">
                    <span className="text-muted small d-block">Journey type</span>
                    <span className={`badge ${journeyCreationMode === 'AUTOMATIC' ? 'bg-info' : 'bg-secondary'}`}>
                      {journeyCreationMode === 'AUTOMATIC' ? '🔄 Automatic' : '✋ Manual'}
                    </span>
                  </div>
                )}
                <p className="text-muted small">
                  {isAutoTracking
                    ? "Automatic journey detection is active. GPS tracking runs continuously. Use manual controls below for optional manual tracking."
                    : "Start a session before you travel. Your position is shared with the server every " +
                      (LOCATION_SEND_EVERY_MS / 1000) +
                      "s while active."
                  }
                </p>
                <div className="d-grid gap-2 mt-auto">
                  <button
                    type="button"
                    className="btn btn-success btn-lg"
                    onClick={handleStartTravel}
                    disabled={loading || isTraveling}
                  >
                    {loading && !isTraveling ? (
                      <>
                        <span className="spinner-border spinner-border-sm me-2" />
                        Starting…
                      </>
                    ) : (
                      "▶ Start travel session"
                    )}
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline-danger btn-lg"
                    onClick={handleStopTravel}
                    disabled={loading || !isTraveling}
                  >
                    {loading && isTraveling ? (
                      <>
                        <span className="spinner-border spinner-border-sm me-2" />
                        Stopping…
                      </>
                    ) : (
                      "⏹ Stop travel session"
                    )}
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div className="col-12 col-lg-4">
            <div className={`card shadow h-100 ${activeSOS ? 'border-warning' : 'border-danger'}`}>
              <div className={`card-header text-white ${activeSOS ? 'bg-warning' : 'bg-danger'}`}>
                <h5 className="mb-0">🚨 Emergency SOS</h5>
              </div>
              <div className="card-body d-flex flex-column">
                {activeSOS ? (
                  <>
                    <div className="alert alert-warning small mb-3">
                      <strong>🔴 SOS Active</strong><br />
                      Emergency alert sent to your parent.
                    </div>
                    <div className="d-grid mt-auto">
                      <button
                        type="button"
                        className="btn btn-outline-warning fw-bold"
                        onClick={handleCancelSOS}
                        disabled={sosLoading}
                      >
                        {sosLoading ? (
                          <>
                            <span className="spinner-border spinner-border-sm me-2" />
                            Cancelling…
                          </>
                        ) : (
                          "Cancel SOS"
                        )}
                      </button>
                    </div>
                  </>
                ) : (
                  <>
                    <p className="small text-muted">
                      Sends your current GPS position immediately. Only use in a real emergency.
                    </p>
                    {sosSuccess ? (
                      <div className="alert alert-success small mb-3">{sosSuccess}</div>
                    ) : null}
                    <div className="d-grid mt-auto">
                      <button
                        type="button"
                        className="btn btn-danger btn-lg fw-bold"
                        onClick={handleSendSOS}
                        disabled={sosLoading}
                      >
                        {sosLoading ? (
                          <>
                            <span className="spinner-border spinner-border-sm me-2" />
                            Sending SOS…
                          </>
                        ) : (
                          "SEND SOS ALERT"
                        )}
                      </button>
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        </div>

        <div className="card shadow-sm border-0 mt-4">
          <div className="card-body">
            <h6 className="text-secondary">Share with parent</h6>
            <p className="small text-muted mb-2">
              Give your parent your student ID or invite code so they can link your account.
            </p>
            <div className="row g-3">
              <div className="col-md-4">
                <div className="text-muted small">Student ID</div>
                <div className="fw-semibold font-monospace">{studentId ?? "—"}</div>
              </div>
              <div className="col-md-4">
                <div className="text-muted small">Invite code</div>
                <div className="fw-semibold font-monospace">{inviteCode || "—"}</div>
              </div>
              <div className="col-md-4">
                <div className="text-muted small">Linked parents</div>
                <div className="fw-semibold">{linkedParentsCount}</div>
              </div>
            </div>
          </div>
        </div>

        {/* Phase 6: Privacy Settings Card */}
        <div className="card shadow-sm border-0 mt-4">
          <div className="card-header bg-white">
            <h5 className="mb-0">🔒 Privacy Settings</h5>
          </div>
          <div className="card-body">
            <p className="small text-muted mb-3">
              Control your location sharing and automatic journey detection preferences.
            </p>

            <div className="mb-3">
              <div className="d-flex justify-content-between align-items-center mb-2">
                <label className="form-label mb-0 fw-semibold">Pause Location Sharing</label>
                <div className="form-check form-switch">
                  <input
                    className="form-check-input"
                    type="checkbox"
                    id="locationSharingToggle"
                    checked={locationSharingPaused}
                    onChange={handleToggleLocationSharing}
                    disabled={privacyLoading}
                  />
                </div>
              </div>
              <p className="small text-muted mb-0">
                {locationSharingPaused
                  ? "Your location is hidden from parents. Location updates are blocked."
                  : "Your location is shared with parents. Location updates are sent when traveling."}
              </p>
            </div>

            <hr />

            <div className="mb-0">
              <div className="d-flex justify-content-between align-items-center mb-2">
                <label className="form-label mb-0 fw-semibold">Automatic Journey Detection</label>
                <div className="form-check form-switch">
                  <input
                    className="form-check-input"
                    type="checkbox"
                    id="autoJourneyToggle"
                    checked={autoJourneyEnabled}
                    onChange={handleToggleAutoJourney}
                    disabled={privacyLoading}
                  />
                </div>
              </div>
              <p className="small text-muted mb-0">
                {autoJourneyEnabled
                  ? "Journeys are automatically tracked when you leave or enter safe places."
                  : "Manual tracking only. Automatic journey detection is disabled."}
              </p>
            </div>
          </div>
        </div>

        <div className="card shadow-sm border-0 mt-4">
          <div className="card-body">
            <h6 className="text-secondary">Safety checklist</h6>
            <ul className="mb-0 small text-muted">
              <li>Keep browser location permission on while traveling.</li>
              <li>Stop the session when you arrive.</li>
              <li>For life-threatening emergencies, also call local emergency services.</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
};

export default StudentDashboard;
