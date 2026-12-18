import { useState, useEffect } from "react";
import {
  createSafePlace,
  getSafePlaces,
  updateSafePlace,
  deleteSafePlace,
  formatApiError,
} from "../../services/api";
import "../Dashboard.css";

const SafePlaces = ({ students, onSafePlacesChanged }) => {
  const [selectedStudentId, setSelectedStudentId] = useState("");
  const [safePlaces, setSafePlaces] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  // Modal states
  const [showAddModal, setShowAddModal] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [selectedPlace, setSelectedPlace] = useState(null);

  // Form states
  const [formData, setFormData] = useState({
    name: "",
    address: "",
    radius_meters: 100,
  });
  const [formLoading, setFormLoading] = useState(false);
  const [formError, setFormError] = useState("");

  // GPS location state for "Use My Current Location"
  const [gpsLoading, setGpsLoading] = useState(false);
  const [gpsError, setGpsError] = useState("");
  const [gpsAddress, setGpsAddress] = useState("");

  // Load safe places when student is selected
  useEffect(() => {
    if (selectedStudentId) {
      loadSafePlaces();
    } else {
      setSafePlaces([]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedStudentId]);

  // Set initial student if only one student exists
  useEffect(() => {
    if (students && students.length === 1) {
      setSelectedStudentId(students[0].student_id.toString());
    }
  }, [students]);

  const loadSafePlaces = async () => {
    if (!selectedStudentId) return;

    setLoading(true);
    setError("");
    setSuccessMessage("");

    try {
      const data = await getSafePlaces(selectedStudentId);
      setSafePlaces(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setLoading(false);
    }
  };

  // Reverse geocode coordinates to get address
  const reverseGeocode = async (lat, lng) => {
    try {
      const response = await fetch(
        `https://nominatim.openstreetmap.org/reverse?lat=${lat}&lon=${lng}&format=json`
      );
      if (response.ok) {
        const data = await response.json();
        return data.display_name || `${lat}, ${lng}`;
      }
    } catch (err) {
      console.error("Reverse geocoding failed:", err);
    }
    return `${lat}, ${lng}`;
  };

  // Handle "Use My Current Location" button
  const handleUseCurrentLocation = () => {
    if (!navigator.geolocation) {
      setGpsError("Geolocation is not supported by your browser");
      return;
    }

    setGpsLoading(true);
    setGpsError("");
    setGpsAddress("");

    navigator.geolocation.getCurrentPosition(
      async (position) => {
        const lat = position.coords.latitude;
        const lng = position.coords.longitude;
        
        // Reverse geocode to get address
        const address = await reverseGeocode(lat, lng);
        setGpsAddress(address);
        setFormData({ ...formData, address });
        setGpsLoading(false);
      },
      (error) => {
        setGpsError("Unable to get current location: " + error.message);
        setGpsLoading(false);
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
    );
  };

  const handleAddPlace = async (e) => {
    e.preventDefault();
    setFormLoading(true);
    setFormError("");

    try {
      if (!formData.name.trim() || !formData.address.trim()) {
        setFormError("Name and address are required");
        setFormLoading(false);
        return;
      }

      const result = await createSafePlace(
        selectedStudentId,
        formData.name,
        formData.address,
        formData.radius_meters
      );

      if (result?.success) {
        setSuccessMessage("Safe place created successfully");
        setShowAddModal(false);
        setFormData({ name: "", address: "", radius_meters: 100 });
        setGpsAddress("");
        await loadSafePlaces();
        if (onSafePlacesChanged) onSafePlacesChanged();
      } else {
        setFormError(result?.message || "Failed to create safe place");
      }
    } catch (err) {
      setFormError(formatApiError(err));
    } finally {
      setFormLoading(false);
    }
  };

  const handleEditPlace = async (e) => {
    e.preventDefault();
    setFormLoading(true);
    setFormError("");

    try {
      if (!formData.name.trim() || !formData.address.trim()) {
        setFormError("Name and address are required");
        setFormLoading(false);
        return;
      }

      const result = await updateSafePlace(selectedPlace.id, {
        name: formData.name,
        address: formData.address,
        radius_meters: formData.radius_meters,
      });

      if (result?.success) {
        setSuccessMessage("Safe place updated successfully");
        setShowEditModal(false);
        setSelectedPlace(null);
        setFormData({ name: "", address: "", radius_meters: 100 });
        await loadSafePlaces();
        if (onSafePlacesChanged) onSafePlacesChanged();
      } else {
        setFormError(result?.message || "Failed to update safe place");
      }
    } catch (err) {
      setFormError(formatApiError(err));
    } finally {
      setFormLoading(false);
    }
  };

  const handleDeletePlace = async () => {
    setFormLoading(true);
    setFormError("");

    try {
      const result = await deleteSafePlace(selectedPlace.id);

      if (result?.success) {
        setSuccessMessage("Safe place deleted successfully");
        setShowDeleteModal(false);
        setSelectedPlace(null);
        await loadSafePlaces();
        if (onSafePlacesChanged) onSafePlacesChanged();
      } else {
        setFormError(result?.message || "Failed to delete safe place");
      }
    } catch (err) {
      setFormError(formatApiError(err));
    } finally {
      setFormLoading(false);
    }
  };

  const openEditModal = (place) => {
    setSelectedPlace(place);
    setFormData({
      name: place.name,
      address: place.address,
      radius_meters: place.radius_meters,
    });
    setShowEditModal(true);
  };

  const openDeleteModal = (place) => {
    setSelectedPlace(place);
    setShowDeleteModal(true);
  };

  if (!students || students.length === 0) {
    return (
      <div className="card border-0 shadow-sm">
        <div className="card-body text-center py-5">
          <p className="text-muted mb-2 fw-semibold">No students linked</p>
          <p className="text-muted small mb-0">
            Link a student first to manage their safe places.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div>
      {/* Student Selector */}
      <div className="card shadow-sm border-0 mb-4">
        <div className="card-header bg-white">
          <h5 className="mb-0">📍 Safe Places Management</h5>
        </div>
        <div className="card-body">
          {error && (
            <div className="alert alert-danger py-2 small" role="alert">
              {error}
            </div>
          )}
          {successMessage && (
            <div className="alert alert-success py-2 small" role="alert">
              {successMessage}
            </div>
          )}
          <div className="mb-3">
            <label htmlFor="studentSelect" className="form-label small text-muted">
              Select Student
            </label>
            <select
              id="studentSelect"
              className="form-select"
              value={selectedStudentId}
              onChange={(e) => setSelectedStudentId(e.target.value)}
            >
              <option value="">-- Select a student --</option>
              {students.map((s) => (
                <option key={s.student_id} value={s.student_id}>
                  {s.full_name || s.username}
                </option>
              ))}
            </select>
          </div>
          {selectedStudentId && (
            <button
              className="btn btn-primary"
              onClick={() => {
                setFormData({ name: "", address: "", radius_meters: 100 });
                setGpsAddress("");
                setGpsError("");
                setShowAddModal(true);
              }}
            >
              ➕ Add Safe Place
            </button>
          )}
        </div>
      </div>

      {/* Safe Places List */}
      {selectedStudentId && (
        <>
          {loading ? (
            <div className="d-flex justify-content-center py-5">
              <div className="spinner-border text-primary" role="status">
                <span className="visually-hidden">Loading…</span>
              </div>
            </div>
          ) : safePlaces.length === 0 ? (
            <div className="card border-0 shadow-sm">
              <div className="card-body text-center py-5">
                <p className="text-muted mb-2 fw-semibold">No safe places configured</p>
                <p className="text-muted small mb-0">
                  Add safe places to enable automatic journey detection for this student.
                </p>
              </div>
            </div>
          ) : (
            <div className="row g-3">
              {safePlaces.map((place) => (
                <div className="col-12 col-md-6 col-lg-4" key={place.id}>
                  <div className="card shadow-sm h-100 border-0">
                    <div className="card-header bg-white d-flex justify-content-between align-items-center">
                      <span className="fw-semibold">{place.name}</span>
                      {place.is_active ? (
                        <span className="badge bg-success">Active</span>
                      ) : (
                        <span className="badge bg-secondary">Inactive</span>
                      )}
                    </div>
                    <div className="card-body">
                      <div className="small text-muted mb-1">Address</div>
                      <div className="mb-2">{place.address}</div>
                      <div className="small text-muted mb-1">Coordinates</div>
                      <div className="font-monospace small mb-2">
                        {parseFloat(place.latitude).toFixed(5)}, {parseFloat(place.longitude).toFixed(5)}
                      </div>
                      <div className="small text-muted mb-1">Radius</div>
                      <div>{place.radius_meters} meters</div>
                    </div>
                    <div className="card-footer bg-white border-0">
                      <div className="d-flex gap-2">
                        <button
                          className="btn btn-sm btn-outline-primary flex-grow-1"
                          onClick={() => openEditModal(place)}
                        >
                          ✏️ Edit
                        </button>
                        <button
                          className="btn btn-sm btn-outline-danger flex-grow-1"
                          onClick={() => openDeleteModal(place)}
                        >
                          🗑️ Delete
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {/* Add Modal */}
      {showAddModal && (
        <div className="modal show d-block" tabIndex="-1" style={{ backgroundColor: "rgba(0,0,0,0.5)" }}>
          <div className="modal-dialog">
            <div className="modal-content">
              <div className="modal-header">
                <h5 className="modal-title">Add Safe Place</h5>
                <button
                  type="button"
                  className="btn-close"
                  onClick={() => {
                    setShowAddModal(false);
                    setFormData({ name: "", address: "", radius_meters: 100 });
                    setFormError("");
                    setGpsAddress("");
                    setGpsError("");
                  }}
                />
              </div>
              <div className="modal-body">
                {formError && (
                  <div className="alert alert-danger py-2 small" role="alert">
                    {formError}
                  </div>
                )}
                {gpsError && (
                  <div className="alert alert-warning py-2 small" role="alert">
                    {gpsError}
                  </div>
                )}
                <form onSubmit={handleAddPlace}>
                  <div className="mb-3">
                    <label htmlFor="placeName" className="form-label small text-muted">
                      Place Name *
                    </label>
                    <input
                      id="placeName"
                      type="text"
                      className="form-control"
                      placeholder="e.g. Home, School, Coaching Centre"
                      value={formData.name}
                      onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                      disabled={formLoading}
                      required
                    />
                  </div>
                  <div className="mb-3">
                    <label htmlFor="placeAddress" className="form-label small text-muted">
                      Full Address *
                    </label>
                    <textarea
                      id="placeAddress"
                      className="form-control"
                      rows="3"
                      placeholder="e.g. 123 Main Street, New Delhi, 110001"
                      value={formData.address}
                      onChange={(e) => setFormData({ ...formData, address: e.target.value })}
                      disabled={formLoading}
                      required
                    />
                    <div className="form-text small text-muted">
                      The address will be automatically converted to coordinates.
                    </div>
                  </div>
                  <div className="mb-3">
                    <button
                      type="button"
                      className="btn btn-outline-secondary btn-sm w-100"
                      onClick={handleUseCurrentLocation}
                      disabled={gpsLoading || formLoading}
                    >
                      {gpsLoading ? (
                        <>
                          <span className="spinner-border spinner-border-sm me-2" />
                          Getting location…
                        </>
                      ) : (
                        "📍 Use My Current Location"
                      )}
                    </button>
                    {gpsAddress && (
                      <div className="form-text small text-success mt-1">
                        ✓ Address detected: {gpsAddress}
                      </div>
                    )}
                  </div>
                  <div className="mb-3">
                    <label htmlFor="placeRadius" className="form-label small text-muted">
                      Radius (meters)
                    </label>
                    <input
                      id="placeRadius"
                      type="number"
                      className="form-control"
                      min="10"
                      max="1000"
                      value={formData.radius_meters}
                      onChange={(e) => setFormData({ ...formData, radius_meters: parseInt(e.target.value) || 100 })}
                      disabled={formLoading}
                    />
                  </div>
                  <div className="d-flex gap-2">
                    <button type="submit" className="btn btn-primary" disabled={formLoading}>
                      {formLoading ? (
                        <>
                          <span className="spinner-border spinner-border-sm me-2" />
                          Creating…
                        </>
                      ) : (
                        "💾 Create Safe Place"
                      )}
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline-secondary"
                      onClick={() => {
                        setShowAddModal(false);
                        setFormData({ name: "", address: "", radius_meters: 100 });
                        setFormError("");
                        setGpsAddress("");
                        setGpsError("");
                      }}
                      disabled={formLoading}
                    >
                      Cancel
                    </button>
                  </div>
                </form>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Edit Modal */}
      {showEditModal && selectedPlace && (
        <div className="modal show d-block" tabIndex="-1" style={{ backgroundColor: "rgba(0,0,0,0.5)" }}>
          <div className="modal-dialog">
            <div className="modal-content">
              <div className="modal-header">
                <h5 className="modal-title">Edit Safe Place</h5>
                <button
                  type="button"
                  className="btn-close"
                  onClick={() => {
                    setShowEditModal(false);
                    setSelectedPlace(null);
                    setFormData({ name: "", address: "", radius_meters: 100 });
                    setFormError("");
                  }}
                />
              </div>
              <div className="modal-body">
                {formError && (
                  <div className="alert alert-danger py-2 small" role="alert">
                    {formError}
                  </div>
                )}
                <form onSubmit={handleEditPlace}>
                  <div className="mb-3">
                    <label htmlFor="editPlaceName" className="form-label small text-muted">
                      Place Name *
                    </label>
                    <input
                      id="editPlaceName"
                      type="text"
                      className="form-control"
                      placeholder="e.g. Home, School, Coaching Centre"
                      value={formData.name}
                      onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                      disabled={formLoading}
                      required
                    />
                  </div>
                  <div className="mb-3">
                    <label htmlFor="editPlaceAddress" className="form-label small text-muted">
                      Full Address *
                    </label>
                    <textarea
                      id="editPlaceAddress"
                      className="form-control"
                      rows="3"
                      placeholder="e.g. 123 Main Street, New Delhi, 110001"
                      value={formData.address}
                      onChange={(e) => setFormData({ ...formData, address: e.target.value })}
                      disabled={formLoading}
                      required
                    />
                    <div className="form-text small text-muted">
                      The address will be automatically converted to coordinates.
                    </div>
                  </div>
                  <div className="mb-3">
                    <label htmlFor="editPlaceRadius" className="form-label small text-muted">
                      Radius (meters)
                    </label>
                    <input
                      id="editPlaceRadius"
                      type="number"
                      className="form-control"
                      min="10"
                      max="1000"
                      value={formData.radius_meters}
                      onChange={(e) => setFormData({ ...formData, radius_meters: parseInt(e.target.value) || 100 })}
                      disabled={formLoading}
                    />
                  </div>
                  <div className="d-flex gap-2">
                    <button type="submit" className="btn btn-primary" disabled={formLoading}>
                      {formLoading ? (
                        <>
                          <span className="spinner-border spinner-border-sm me-2" />
                          Updating…
                        </>
                      ) : (
                        "💾 Update Safe Place"
                      )}
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline-secondary"
                      onClick={() => {
                        setShowEditModal(false);
                        setSelectedPlace(null);
                        setFormData({ name: "", address: "", radius_meters: 100 });
                        setFormError("");
                      }}
                      disabled={formLoading}
                    >
                      Cancel
                    </button>
                  </div>
                </form>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Delete Confirmation Modal */}
      {showDeleteModal && selectedPlace && (
        <div className="modal show d-block" tabIndex="-1" style={{ backgroundColor: "rgba(0,0,0,0.5)" }}>
          <div className="modal-dialog">
            <div className="modal-content">
              <div className="modal-header">
                <h5 className="modal-title">Delete Safe Place</h5>
                <button
                  type="button"
                  className="btn-close"
                  onClick={() => {
                    setShowDeleteModal(false);
                    setSelectedPlace(null);
                    setFormError("");
                  }}
                />
              </div>
              <div className="modal-body">
                {formError && (
                  <div className="alert alert-danger py-2 small" role="alert">
                    {formError}
                  </div>
                )}
                <p>Are you sure you want to delete <strong>{selectedPlace.name}</strong>?</p>
                <p className="text-muted small">
                  This action cannot be undone. Automatic journey detection will no longer use this safe place.
                </p>
                <div className="d-flex gap-2 mt-3">
                  <button className="btn btn-danger" onClick={handleDeletePlace} disabled={formLoading}>
                    {formLoading ? (
                      <>
                        <span className="spinner-border spinner-border-sm me-2" />
                        Deleting…
                      </>
                    ) : (
                      "🗑️ Delete"
                    )}
                  </button>
                  <button
                    className="btn btn-outline-secondary"
                    onClick={() => {
                      setShowDeleteModal(false);
                      setSelectedPlace(null);
                      setFormError("");
                    }}
                    disabled={formLoading}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default SafePlaces;
