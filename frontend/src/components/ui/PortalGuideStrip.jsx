import React from 'react';

/**
 * Compact 3-4 step "How this portal works" strip so every user immediately
 * understands the workflow in plain English.
 */
export default function PortalGuideStrip({ steps }) {
  if (!Array.isArray(steps) || steps.length === 0) return null;
  return (
    <div className="portal-guide-strip" aria-label="Portal workflow guide">
      {steps.map((s, idx) => (
        <div key={s.title} className="portal-guide-strip__step">
          <span className="portal-guide-strip__num">{idx + 1}</span>
          <div>
            <strong>{s.title}</strong>
            <span>{s.desc}</span>
          </div>
        </div>
      ))}
    </div>
  );
}
