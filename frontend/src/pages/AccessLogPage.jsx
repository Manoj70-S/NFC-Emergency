import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiRequest } from '../api/client';
import {
  ShieldCheck,
  ArrowLeft,
  Clock,
  Globe,
  UserCheck,
  Smartphone,
  CheckCircle2,
  Download,
  MapPin,
} from 'lucide-react';

export default function AccessLogPage() {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const handleExportCsv = () => {
    if (!logs || logs.length === 0) return;
    const headers = ['Verified User', 'Role', 'Purpose', 'Device', 'Timestamp', 'Origin IP', 'Verification'];
    const rows = logs.map((log) => [
      `"${(log.accessor_name || log.doctor_name || 'Verified Staff').replace(/"/g, '""')}"`,
      `"${(log.role || 'doctor').replace(/"/g, '""')}"`,
      `"${(log.purpose || 'Clinical record review').replace(/"/g, '""')}"`,
      `"${(log.device_name || 'Verified Portal').replace(/"/g, '""')}"`,
      `"${new Date(log.timestamp).toISOString()}"`,
      `"${log.ip_address || '127.0.0.1'}"`,
      `"${log.is_break_glass ? 'Break-Glass' : log.identity_confirmed ? 'Confirmed' : 'Logged'}"`,
    ]);
    const csvContent = 'data:text/csv;charset=utf-8,' + [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute('download', `healthtag_clinical_audit_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  useEffect(() => {
    async function fetchLogs() {
      setLoading(true);
      try {
        const res = await apiRequest('/patient/access-log/');
        if (res.ok) {
          const data = await res.json();
          setLogs(data);
        } else {
          setError('Failed to load audit access logs.');
        }
      } catch {
        setError('Network error while retrieving audit trail.');
      } finally {
        setLoading(false);
      }
    }
    fetchLogs();
  }, []);

  return (
    <div className="page-container">
      <div className="record-top-bar" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
        <Link to="/patient" className="btn-back-link">
          <ArrowLeft size={16} /> Back to Patient Profile
        </Link>
        <button
          type="button"
          onClick={handleExportCsv}
          disabled={logs.length === 0}
          className="ui-btn ui-btn--outline ui-btn--sm"
          style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
        >
          <Download size={15} /> Export Audit Report (CSV)
        </button>
      </div>

      <div className="card access-log-card">
        <div className="access-log-header">
          <div className="brand-icon-wrapper">
            <ShieldCheck size={28} className="text-primary" />
          </div>
          <div>
            <h2>Clinical Access Audit Trail</h2>
            <p className="subtitle">
              Every authorized medical access to your full chart is permanently recorded here.
            </p>
          </div>
        </div>

        <div className="audit-info-banner">
          <p>
            <strong>Healthcare Security &amp; Privacy Policy:</strong> Whenever a verified user (doctor,
            receptionist, claims officer, or administrator) views your name or protected profile, our backend
            records an audit log entry capturing their identity, role, purpose, timestamp, device, and IP address.
          </p>
        </div>

        {error && <div className="alert-card alert-danger">{error}</div>}

        {loading ? (
          <div className="loading-container">
            <div className="spinner"></div>
            <p>Loading security audit logs...</p>
          </div>
        ) : logs.length === 0 ? (
          <div className="empty-logs-box">
            <ShieldCheck size={40} className="text-muted" />
            <h3>No Protected Access Recorded Yet</h3>
            <p>No verified personnel have viewed your name or medical profile so far.</p>
          </div>
        ) : (
          <div className="log-table-container">
            <table className="log-table">
              <thead>
                <tr>
                  <th>Verified User</th>
                  <th>Role</th>
                  <th>Purpose</th>
                  <th>Device / Portal</th>
                  <th>Timestamp</th>
                  <th>Origin IP</th>
                  <th>Verification</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((log) => (
                  <tr key={log.id}>
                    <td>
                      <div className="physician-col">
                        <UserCheck size={16} className="text-primary" />
                        <strong>{log.accessor_name || log.doctor_name}</strong>
                      </div>
                    </td>
                    <td>
                      <span className="badge-standard">{log.role || 'doctor'}</span>
                    </td>
                    <td>{log.purpose || 'Clinical record review'}</td>
                    <td>
                      <div
                        className="device-col"
                        style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.85rem' }}
                      >
                        <Smartphone size={14} className="text-muted" />
                        <span>{log.device_name || 'Verified Portal'}</span>
                      </div>
                    </td>
                    <td>
                      <div className="time-col">
                        <Clock size={14} className="text-muted" />
                        <span>{new Date(log.timestamp).toLocaleString()}</span>
                      </div>
                    </td>
                    <td>
                      <div className="ip-col">
                        <Globe size={14} className="text-muted" />
                        <code>{log.ip_address || '127.0.0.1'}</code>
                        {log.latitude && log.longitude && (
                          <div style={{ marginTop: '3px' }}>
                            <a
                              href={`https://maps.google.com/?q=${log.latitude},${log.longitude}`}
                              target="_blank"
                              rel="noopener noreferrer"
                              style={{
                                fontSize: '11px',
                                color: 'var(--color-primary, #0284c7)',
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: '3px',
                                textDecoration: 'none',
                              }}
                            >
                              <MapPin size={11} /> Clinic Map ({Number(log.latitude).toFixed(3)}, {Number(log.longitude).toFixed(3)})
                            </a>
                          </div>
                        )}
                      </div>
                    </td>
                    <td>
                      {log.is_break_glass ? (
                        <span className="badge-standard">Break-Glass</span>
                      ) : log.identity_confirmed ? (
                        <span className="badge-confirmed">
                          <CheckCircle2 size={13} /> Confirmed
                        </span>
                      ) : (
                        <span className="badge-standard">Logged</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
