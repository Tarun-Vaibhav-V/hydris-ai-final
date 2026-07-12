import React from 'react';

interface LandingViewProps {
  onLoginClick: () => void;
}

export default function LandingView({ onLoginClick }: LandingViewProps) {
  return (
    <div className="landing-container">
      <div className="landing-nav glass">
        <div className="brand">
          <span className="logo">💧</span> Hydris <b>AI</b>
        </div>
        <div className="nav-links">
          <span>Platform</span>
          <span>Solutions</span>
          <span>Data & Tech</span>
          <span>Pricing</span>
        </div>
        <button className="primary" onClick={onLoginClick}>Sign In</button>
      </div>

      <div className="landing-hero">
        <div className="hero-content">
          <h1>Master Water Risk with Basin Intelligence.</h1>
          <p>
            Predict, mitigate, and adapt to global water challenges using
            Hydris AI's advanced intelligence and analytics platform. Understand
            droughts, floods, and groundwater depletion with satellite-driven truth.
          </p>
          <div className="hero-actions">
            <button className="primary large" onClick={onLoginClick}>Explore Platform</button>
            <button className="secondary large">Watch Video</button>
          </div>
        </div>
        <div className="hero-visual">
          <div className="globe-mockup glass">
            <div className="globe-pulse"></div>
            <div className="insight-card glass">
              <span className="risk-dot high"></span>
              <div>
                <strong>Water Scarcity</strong>
                <span>Colorado River Basin (High Risk)</span>
              </div>
            </div>
            <div className="insight-card alt glass">
              <span className="risk-dot moderate"></span>
              <div>
                <strong>Drought Risk</strong>
                <span>Elevated (68%)</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
