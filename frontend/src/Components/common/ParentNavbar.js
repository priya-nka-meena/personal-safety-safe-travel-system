import { useContext } from "react";
import { useNavigate } from "react-router-dom";
import { AuthContext } from "../../context/AuthContext";
import StatusBadge from "./StatusBadge";

/**
 * Parent-specific navbar with section navigation
 * Features SafeTravel branding, navigation links, and profile indicator
 */
const ParentNavbar = ({ currentView, onViewChange }) => {
  const { role, logout } = useContext(AuthContext);
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const navItems = [
    { id: 'monitoring', label: 'Live Monitoring', icon: '📡' },
    { id: 'history', label: 'Travel History', icon: '📜' },
    { id: 'alerts', label: 'SOS Alerts', icon: '🚨' },
    { id: 'sos-history', label: 'SOS History', icon: '📋' },
    { id: 'safe-places', label: 'Safe Places', icon: '📍' },
  ];

  return (
    <nav className="navbar navbar-expand-lg">
      <div className="container-fluid px-3 px-lg-4">
        {/* Branding */}
        <a
          className="navbar-brand d-flex align-items-center gap-2"
          href="/parent-dashboard"
          onClick={(e) => {
            e.preventDefault();
            onViewChange('monitoring');
          }}
        >
          <span className="fs-4" aria-hidden="true">
            🛡️
          </span>
          <span className="fw-semibold">SafeTravel</span>
        </a>

        {/* Mobile Toggle */}
        <button
          className="navbar-toggler"
          type="button"
          data-bs-toggle="collapse"
          data-bs-target="#parentNavbar"
          aria-controls="parentNavbar"
          aria-expanded="false"
          aria-label="Toggle navigation"
        >
          <span className="navbar-toggler-icon" />
        </button>

        {/* Navbar Content */}
        <div className="collapse navbar-collapse" id="parentNavbar">
          {/* Navigation Links */}
          <ul className="navbar-nav me-auto mb-2 mb-lg-0">
            {navItems.map((item) => (
              <li className="nav-item" key={item.id}>
                <button
                  className={`nav-link ${
                    currentView === item.id
                      ? 'active'
                      : ''
                  }`}
                  onClick={() => onViewChange(item.id)}
                  type="button"
                >
                  <span className="me-1" aria-hidden="true">
                    {item.icon}
                  </span>
                  {item.label}
                </button>
              </li>
            ))}
          </ul>

          {/* Right Side: Profile & Logout */}
          <div className="d-flex flex-column flex-lg-row align-items-lg-center gap-2 gap-lg-3">
            <StatusBadge
              status="active"
              label={role || "parent"}
              icon="👤"
            />
            <button
              type="button"
              className="btn btn-outline-light btn-sm"
              onClick={handleLogout}
            >
              Logout
            </button>
          </div>
        </div>
      </div>
    </nav>
  );
};

export default ParentNavbar;
