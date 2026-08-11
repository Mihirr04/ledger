export default function CompanyPicker({ profiles, selectedProfileId, onChange, disabled }) {
  return (
    <label className="field">
      <span className="field-label">Company profile</span>
      <select
        value={selectedProfileId}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled || profiles.length === 0}
      >
        {profiles.length === 0 && <option value="">No profiles available</option>}
        {profiles.map((profile) => (
          <option key={profile.id} value={profile.id}>
            {profile.company_name}
          </option>
        ))}
      </select>
    </label>
  );
}
