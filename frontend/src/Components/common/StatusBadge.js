import React from 'react';

/**
 * StatusBadge - Consistent status badge component using design system colors
 * @param {string} status - Status type: 'safe', 'traveling', 'outside', 'paused', 'sos', 'active', 'resolved', 'cancelled'
 * @param {string} label - Optional custom label (defaults to status name)
 * @param {string} icon - Optional icon/emoji to display
 */
const StatusBadge = ({ status, label, icon }) => {
  const getStatusClass = () => {
    switch (status?.toLowerCase()) {
      case 'safe':
      case 'inside':
      case 'resolved':
        return 'badge-safe';
      case 'traveling':
      case 'active':
        return 'badge-traveling';
      case 'outside':
      case 'cancelled':
        return 'badge-outside';
      case 'paused':
        return 'badge-paused';
      case 'sos':
      case 'emergency':
      case 'danger':
        return 'badge-sos';
      default:
        return 'badge-paused';
    }
  };

  const getDefaultLabel = () => {
    switch (status?.toLowerCase()) {
      case 'safe':
      case 'inside':
        return 'Safe';
      case 'traveling':
      case 'active':
        return 'Active';
      case 'outside':
        return 'Outside';
      case 'paused':
        return 'Paused';
      case 'sos':
      case 'emergency':
      case 'danger':
        return 'SOS';
      case 'resolved':
        return 'Resolved';
      case 'cancelled':
        return 'Cancelled';
      default:
        return status || 'Unknown';
    }
  };

  const displayLabel = label || getDefaultLabel();

  return (
    <span className={`badge ${getStatusClass()}`}>
      {icon && <span>{icon}</span>}
      {displayLabel}
    </span>
  );
};

export default StatusBadge;
