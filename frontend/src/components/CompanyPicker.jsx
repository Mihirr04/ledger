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
        {/* Explicit empty option. Screening is the default, so no profile is
            selected until the analyst picks one, and without this the select
            would render its first company while the value behind it is still
            empty: the control would look chosen while the submit button
            stayed disabled with nothing on screen explaining why. */}
        {profiles.length > 0 && <option value="">Select a company</option>}
        {profiles.map((profile) => (
          <option key={profile.id} value={profile.id}>
            {profile.company_name}
          </option>
        ))}
      </select>
    </label>
  );
}
