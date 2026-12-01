import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import {
  Activity,
  ShieldCheck,
  ShieldAlert,
  User,
  LogOut,
  FileText,
  Lock,
  ExternalLink,
  Sun,
  Moon,
  Menu,
  X,
  Stethoscope,
  Building2,
} from 'lucide-react';
import Badge from './ui/Badge';
import Button from './ui/Button';

export default function Navbar() {
  const { user, isAuthenticated, logout, isPatient, isDoctor, isReceptionist, isClaimsOfficer, isInsurerReviewer } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [theme, setTheme] = useState(() => {
    return localStorage.getItem('app_theme') || 'light';
  });

  useEffect(() => {
    if (theme === 'dark') {
      document.documentElement.setAttribute('data-theme', 'dark');
    } else {
      document.documentElement.removeAttribute('data-theme');
    }
    localStorage.setItem('app_theme', theme);
  }, [theme]);

  // Close mobile drawer upon route change
  useEffect(() => {
    setMobileMenuOpen(false);
  }, [location.pathname]);

  const toggleTheme = () => {
    setTheme((prev) => (prev === 'light' ? 'dark' : 'light'));
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <header className="site-header" role="banner">
      <div className="site-header__container">
        {/* Brand */}
        <Link to="/" className="site-header__brand" aria-label="NFC Medical ID Home">
          <div className="site-header__brand-icon-wrap" aria-hidden="true">
            <Activity className="site-header__brand-icon" size={22} />
          </div>
          <div className="site-header__brand-meta">
            <span className="site-header__brand-title">NFC Medical ID</span>
            <span className="site-header__brand-subtitle">Emergency Response Platform</span>
          </div>
        </Link>

        {/* Desktop Navigation */}
        <nav className="site-header__nav" aria-label="Primary navigation">
          {isAuthenticated ? (
            <div className="site-header__nav-group">
              {/* Role-Specific Nav Links */}
              <div className="site-header__links">
                {isDoctor && (
                  <Link
                    to="/doctor"
                    className={`site-header__link ${location.pathname.startsWith('/doctor') ? 'is-active' : ''}`}
                  >
                    <Stethoscope size={16} /> Doctor Dashboard
                  </Link>
                )}

                {isReceptionist && (
                  <Link
                    to="/receptionist"
                    className={`site-header__link ${location.pathname === '/receptionist' ? 'is-active' : ''}`}
                  >
                    <Building2 size={16} /> Admissions & Billing
                  </Link>
                )}

                {isClaimsOfficer && (
                  <Link
                    to="/claims"
                    className={`site-header__link ${location.pathname === '/claims' ? 'is-active' : ''}`}
                  >
                    <FileText size={16} /> Claims Adjudication
                  </Link>
                )}

                {isInsurerReviewer && (
                  <Link
                    to="/insurer"
                    className={`site-header__link ${location.pathname === '/insurer' ? 'is-active' : ''}`}
                  >
                    <ShieldCheck size={16} /> Insurer Demo
                  </Link>
                )}

                {isPatient && (
                  <>
                    <Link
                      to="/patient"
                      className={`site-header__link ${location.pathname === '/patient' ? 'is-active' : ''}`}
                    >
                      <User size={16} /> My ID & Contacts
                    </Link>
                    <Link
                      to="/patient/access-log"
                      className={`site-header__link ${location.pathname === '/patient/access-log' ? 'is-active' : ''}`}
                    >
                      <Lock size={16} /> Access Log
                    </Link>
                  </>
                )}
              </div>

              {/* User Persona Badge */}
              <div className="site-header__user-badge">
                {isDoctor ? (
                  user.is_verified ? (
                    <Badge variant="success" icon={ShieldCheck}>
                      Dr. {user.last_name || user.username}
                    </Badge>
                  ) : (
                    <Badge variant="warning" icon={ShieldAlert}>
                      Dr. {user.last_name || user.username} (Pending)
                    </Badge>
                  )
                ) : isReceptionist ? (
                  <Badge variant="primary" icon={Building2}>
                    {user.first_name || user.username} (Reception)
                  </Badge>
                ) : isClaimsOfficer ? (
                  <Badge variant="warning" icon={ShieldCheck}>
                    {user.first_name || user.username} (Adjudicator)
                  </Badge>
                ) : isPatient ? (
                  <Badge variant="primary" icon={User}>
                    {user.first_name || user.username}
                  </Badge>
                ) : (
                  <Badge variant="restricted" icon={ShieldCheck}>
                    Admin
                  </Badge>
                )}
              </div>

              {/* Theme Toggle */}
              <button
                type="button"
                onClick={toggleTheme}
                className="site-header__theme-btn"
                aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
                title={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
              >
                {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
              </button>

              {/* Sign Out Button */}
              <Button
                variant="outline"
                size="sm"
                icon={LogOut}
                onClick={handleLogout}
                aria-label="Sign out of account"
              >
                Logout
              </Button>
            </div>
          ) : (
            <div className="site-header__auth-group">
              <button
                type="button"
                onClick={toggleTheme}
                className="site-header__theme-btn"
                aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
                title={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
              >
                {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
              </button>
              <Link to="/login" className="site-header__auth-login">
                Sign In
              </Link>
              <Link to="/register" className="ui-btn ui-btn--primary ui-btn--sm">
                Register
              </Link>
            </div>
          )}
        </nav>

        {/* Mobile Menu Button */}
        <div className="site-header__mobile-actions">
          <button
            type="button"
            onClick={toggleTheme}
            className="site-header__theme-btn"
            aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
          >
            {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
          </button>
          <button
            type="button"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            className="site-header__mobile-toggle"
            aria-label={mobileMenuOpen ? 'Close menu' : 'Open menu'}
            aria-expanded={mobileMenuOpen}
          >
            {mobileMenuOpen ? <X size={24} /> : <Menu size={24} />}
          </button>
        </div>
      </div>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="site-header__mobile-drawer" role="dialog" aria-modal="true">
          <div className="site-header__mobile-content">
            {isAuthenticated ? (
              <>
                <div className="site-header__mobile-user">
                  <span className="site-header__mobile-user-label">Signed in as</span>
                  <strong className="site-header__mobile-user-name">
                    {user?.first_name || user?.username}
                  </strong>
                  <div style={{ marginTop: '6px' }}>
                    {isDoctor && (
                      <Badge variant={user?.is_verified ? 'success' : 'warning'} icon={Stethoscope}>
                        {user?.is_verified ? 'Verified ER Physician' : 'Doctor (License Pending)'}
                      </Badge>
                    )}

                {isReceptionist && (
                      <Badge variant="primary" icon={Building2}>
                        Hospital Receptionist
                      </Badge>
                    )}
                    {isClaimsOfficer && (
                      <Badge variant="warning" icon={ShieldCheck}>
                        Claims Adjudicator
                      </Badge>
                    )}
                    {isPatient && (
                      <Badge variant="primary" icon={User}>
                        Patient Account
                      </Badge>
                    )}
                  </div>
                </div>

                <div className="site-header__mobile-nav-links">
                  {isDoctor && (
                    <Link to="/doctor" className="site-header__mobile-link">
                      <Stethoscope size={18} /> Doctor Dashboard
                    </Link>
                  )}

                {isReceptionist && (
                    <Link to="/receptionist" className="site-header__mobile-link">
                      <Building2 size={18} /> Admissions & Billing Desk
                    </Link>
                  )}
                  {isClaimsOfficer && (
                    <Link to="/claims" className="site-header__mobile-link">
                      <FileText size={18} /> Claims Adjudication Desk
                    </Link>
                  )}
                  {isPatient && (
                    <>
                      <Link to="/patient" className="site-header__mobile-link">
                        <User size={18} /> My Medical ID & Contacts
                      </Link>
                      <Link to="/patient/access-log" className="site-header__mobile-link">
                        <Lock size={18} /> Clinical Access Log
                      </Link>
                    </>
                  )}
                </div>

                <div className="site-header__mobile-footer">
                  <Button
                    variant="danger"
                    size="md"
                    fullWidth
                    icon={LogOut}
                    onClick={handleLogout}
                  >
                    Logout
                  </Button>
                </div>
              </>
            ) : (
              <div className="site-header__mobile-auth">
                <Link to="/login" className="ui-btn ui-btn--secondary ui-btn--md ui-btn--full">
                  Sign In
                </Link>
                <Link to="/register" className="ui-btn ui-btn--primary ui-btn--md ui-btn--full" style={{ marginTop: '10px' }}>
                  Create Patient Account
                </Link>
              </div>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
