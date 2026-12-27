import { type Details, GENDERS } from "../api";
import { LinesField, NumberField, SelectField, TextField } from "./fields";

const YES_NO = ["Yes", "No"] as const;

interface Props {
  value: Details;
  onChange: (value: Details) => void;
}

export function DetailsForm({ value, onChange }: Props) {
  const relocate = value.relocate === null ? null : value.relocate ? "Yes" : "No";
  return (
    <section>
      <h2>Your details</h2>
      <p>
        Job forms often ask for these. All are optional, and NextLeap never guesses the
        ones you leave blank.
      </p>
      <div className="fields">
        <NumberField
          label="Notice period"
          hint="In days"
          max={365}
          value={value.notice_period_days}
          onChange={(notice_period_days) => onChange({ ...value, notice_period_days })}
        />
        <TextField
          label="Work authorization"
          hint="For example, Indian citizen"
          value={value.work_authorization}
          onChange={(work_authorization) => onChange({ ...value, work_authorization })}
        />
        <NumberField
          label="Current CTC"
          hint="In lakhs per year"
          max={10000}
          step="any"
          value={value.current_ctc_lpa}
          onChange={(current_ctc_lpa) => onChange({ ...value, current_ctc_lpa })}
        />
        <NumberField
          label="Expected CTC"
          hint="In lakhs per year"
          max={10000}
          step="any"
          value={value.expected_ctc_lpa}
          onChange={(expected_ctc_lpa) => onChange({ ...value, expected_ctc_lpa })}
        />
        <SelectField
          label="Willing to relocate"
          options={YES_NO}
          value={relocate}
          onChange={(answer) =>
            onChange({ ...value, relocate: answer && answer === "Yes" })
          }
        />
        <SelectField
          label="Gender"
          options={GENDERS}
          value={value.gender}
          onChange={(gender) => onChange({ ...value, gender })}
        />
        <LinesField
          label="Preferred locations"
          hint="One per line, for example Bengaluru or Remote. Jobs in the first one come first."
          value={value.preferred_locations}
          onChange={(preferred_locations) =>
            onChange({ ...value, preferred_locations })
          }
        />
      </div>
    </section>
  );
}
