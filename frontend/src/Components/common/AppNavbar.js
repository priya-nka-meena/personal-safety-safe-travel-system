import { useContext } from "react";
import { useNavigate, Link } from "react-router-dom";
import { AuthContext } from "../../context/AuthContext";
import StatusBadge from "./StatusBadge";

const dashboardPath = (r) => {
  if (!r) return "/login";
  const x = r.toLowerCase();
  if (x === "student") return "/student-dashboard";
  if (x === "parent") return "/parent-dashboard";
  if (x === "admin" || x === "staff") return "/admin-dashboard";
  return "/login";
};

/**
 * Responsive safety-platform navbar with role-based home link.
 * Uses design system colors and responsive layout.
 */
const AppNavbar = ({ title, subtitle }) => {
  const { role, logout } = useContext(AuthContext);
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <nav className="navbar navbar-expand-lg">
      <div className="container-fluid px-3 px-lg-4">
        <Link
          className="navbar-brand d-flex align-items-center gap-2"
          to={dashboardPath(role)}
        >
          <span className="fs-4" aria-hidden="true">
            🛡️
          </span>
          <span className="fw-semibold">{title}</span>
        </Link>
        <button
          className="navbar-toggler"
          type="button"
          data-bs-toggle="collapse"
          data-bs-target="#mainNavbar"
          aria-controls="mainNavbar"
          aria-expanded="false"
          aria-label="Toggle navigation"
        >
          <span className="navbar-toggler-icon" />
        </button>

        <div className="collapse navbar-collapse" id="mainNavbar">
          <div className="navbar-nav me-auto mb-2 mb-lg-0">
            {subtitle && (
              <span className="nav-link text-white-50 small d-lg-inline py-lg-2">
                {subtitle}
              </span>
            )}
          </div>

          <div className="d-flex flex-column flex-lg-row align-items-lg-center gap-2 gap-lg-3">
            <StatusBadge
              status="active"
              label={role || "unknown"}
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

export default AppNavbar;
