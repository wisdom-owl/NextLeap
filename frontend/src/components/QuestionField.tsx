import type { Question } from "../api";
import { ChecksField, LongTextField, SelectField, TextField } from "./fields";

interface Props {
  question: Question;
  values: string[];
  onChange: (values: string[]) => void;
}

/** One question from an application form, with the input that suits it. */
export function QuestionField({ question, values, onChange }: Props) {
  const label = question.required ? question.label : `${question.label} (optional)`;
  const hint = [question.description, question.note].filter(Boolean).join(" · ");
  const shared = { label, hint: hint || undefined };
  const value = values[0] ?? null;
  const change = (text: string | null) => onChange(text ? [text] : []);

  if (question.kind === "choices") {
    return (
      <ChecksField
        {...shared}
        options={question.options}
        value={values}
        onChange={onChange}
      />
    );
  }
  if (question.kind === "choice") {
    return (
      <SelectField
        {...shared}
        options={question.options}
        value={value}
        onChange={change}
      />
    );
  }
  if (question.kind === "long_text") {
    return <LongTextField {...shared} value={value} onChange={change} />;
  }
  const type =
    question.kind === "number" || question.kind === "date" ? question.kind : "text";
  return <TextField {...shared} type={type} value={value} onChange={change} />;
}
