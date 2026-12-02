import React from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import {
  Activity,
  Smartphone,
  ShieldCheck,
  Lock,
  ArrowRight,
  ExternalLink,
  Heart,
  Stethoscope,
} from 'lucide-react';

export default function HomePage() {
  const { user, isAuthenticated } = useAuth();

  // Test tokens from the seed command
  const aliceToken = 'anWsFn0II6K6Xrnpko6baw';
  const aliceUrl = `${typeof window !== 'undefined' ? window.location.origin : ''}/t/${aliceToken}`;

  const portalHome = {
    patient: { path: '/patient', label: 'Open My Health & Student/Patient Portal' },
    doctor: { path: '/doctor', label: 'Open Doctor Portal' },
    receptionist: { path: '/receptionist', label: 'Open Hospital Reception & Billing' },
    claims_officer: { path: '/claims', label: 'Open Claims Adjudication Desk' },
    insurer_reviewer: { path: '/insurer', label: 'Open Insurer Claims Portal' },
  }[user?.role] || { path: '/login', label: 'Sign In to Portal' };

  return (
    <div className="home-container">
      {/* Hero Section */}
      <section className="hero-section">
        <div className="hero-content">
          <div className="hero-badge">
            <Smartphone size={16} />
            <span>Tap-to-Save-Lives NFC Medical ID</span>
          </div>
          <h1>HealthTag Medical ID</h1>
          <p className="hero-subtitle">
            One NFC tap gives bystanders and paramedics instant emergency blood group and contact info—without
            exposing your name. Verified doctors, receptionists, and insurers sign in for full clinical and billing workflows.
          </p>

          <div className="hero-cta-group">
            {isAuthenticated ? (
              <Link to={portalHome.path} className="btn-primary btn-lg">
                {portalHome.label} <ArrowRight size={18} />
              </Link>
            ) : (
              <>
                <Link to="/login" className="btn-primary btn-lg">
                  Sign In to Portal <ArrowRight size={18} />
                </Link>
                <Link to="/register" className="btn-secondary btn-lg">
                  Create Patient / Doctor Account
                </Link>
              </>
            )}
          </div>
        </div>
      </section>

      {/* NFC Dual-View Architecture Graphic / Explainer */}
      <section className="architecture-section">
        <h2>How It Works</h2>
        <div className="architecture-grid">
          <div className="arch-card arch-public">
            <div className="arch-card-header">
              <Heart className="text-danger" size={28} />
              <h3>Public Emergency Tap</h3>
              <span className="badge-public">No Login Required</span>
            </div>
            <p>
              When a bystander or paramedic taps the physical NFC tag, their smartphone immediately
              opens the emergency page:
            </p>
            <ul className="feature-list">
              <li>✓ High-contrast Blood Group badge</li>
              <li>✓ Up to 2 emergency contacts (Relation + Phone only)</li>
              <li>✓ One-tap <strong>"Call Emergency Contact"</strong> button</li>
              <li>✓ Opt-in Allergies &amp; Critical Conditions (off by default)</li>
              <li>✗ Name, contact names, photo, DOB, address, ABHA ID &amp; insurance are NEVER public</li>
            </ul>
            <div className="arch-action" style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              <a
                href={aliceUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-test-tap"
              >
                Test Public Tap (Demo HealthTag) <ExternalLink size={14} />
              </a>
              <div style={{ textAlign: 'center', fontSize: '0.78rem' }}>
                <span style={{ color: '#64748b' }}>Demo NFC URL: </span>
                <a
                  href={aliceUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{
                    color: 'var(--danger)',
                    wordBreak: 'break-all',
                    textDecoration: 'underline',
                    fontWeight: 500,
                  }}
                >
                  {aliceUrl}
                </a>
              </div>
            </div>
          </div>

          <div className="arch-card arch-doctor">
            <div className="arch-card-header">
              <Stethoscope className="text-primary" size={28} />
              <h3>Verified Doctor Access</h3>
              <span className="badge-verified-inline">JWT + License Check</span>
            </div>
            <p>
              On the exact same NFC URL, a clinician clicks "Doctor Sign In". The server verifies
              their active license and unlocks:
            </p>
            <ul className="feature-list">
              <li>✓ Full residential address</li>
              <li>✓ Active clinical conditions & diagnoses</li>
              <li>✓ Known drug & environmental allergies</li>
              <li>✓ Current medications & active dosages</li>
              <li>✓ Surgical history & physician notes</li>
              <li>🔒 Automatically writes an AccessLog audit entry</li>
            </ul>
            <div className="arch-action">
              <Link to={`/records/${aliceToken}`} className="btn-test-doctor">
                View Clinical Chart (Doctor) <ExternalLink size={14} />
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Security Principles */}
      <section className="security-section">
        <h2>Built-in Security Principles</h2>
        <div className="security-grid">
          <div className="sec-item">
            <Lock size={24} className="text-primary" />
            <h4>128-Bit URL Entropy</h4>
            <p>
              Tag tokens are generated with <code>secrets.token_urlsafe(16)</code>. Never sequential,
              making brute force guessing computationally infeasible.
            </p>
          </div>

          <div className="sec-item">
            <ShieldCheck size={24} className="text-primary" />
            <h4>Admin Doctor Approval</h4>
            <p>
              Physician accounts are set to <code>is_verified=False</code> by default. Only a system
              admin can verify license numbers.
            </p>
          </div>

          <div className="sec-item">
            <Activity size={24} className="text-primary" />
            <h4>Rate Limiting & Audit</h4>
            <p>
              Public endpoints are rate-limited to 20 req/min per IP. Every single protected profile
              view generates an audit log entry.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
