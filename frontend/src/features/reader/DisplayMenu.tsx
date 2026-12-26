import { ALargeSmall } from "lucide-react";
import type { SettingsResponse, SettingsUpdateRequest } from "../../api/types";
import { Popover } from "../../components/Popover";
import { Segments } from "../../components/Segments";

const sizes = [
  { value: "small", label: "Small", pixels: 19 },
  { value: "medium", label: "Medium", pixels: 21 },
  { value: "large", label: "Large", pixels: 24 },
  { value: "xl", label: "Extra large", pixels: 28 },
];
const fonts = [
  {
    value: "literata",
    label: "Literata",
    family: '"Literata Variable", Georgia, serif',
  },
  {
    value: "georgia",
    label: "Georgia",
    family: 'Georgia, "Times New Roman", serif',
  },
  {
    value: "figtree",
    label: "Figtree",
    family: '"Figtree Variable", system-ui, sans-serif',
  },
];
const colors = [
  { value: "pictures", label: "Match pictures" },
  { value: "dark", label: "Dark" },
  { value: "light", label: "Light" },
];

type Reading = Pick<
  SettingsResponse,
  "reader_font_family" | "reader_font_size" | "reader_colors"
>;
type Props = {
  settings: Reading;
  onChange: (change: SettingsUpdateRequest) => void;
};

/** The story's text as the reader set it. */
export function textStyle(settings: Reading) {
  const font = fonts.find(({ value }) => value === settings.reader_font_family);
  const size = sizes.find(({ value }) => value === settings.reader_font_size);
  return {
    fontFamily: (font ?? fonts[0]).family,
    "--text-size": `${(size ?? sizes[1]).pixels}px`,
  };
}

export function DisplayOptions({ settings, onChange }: Props) {
  return (
    <div className="display">
      <h3>Text size</h3>
      <Segments
        label="Text size"
        className="segments segments--fill"
        options={sizes.map(({ value, label, pixels }) => ({
          value,
          label,
          show: <span style={{ fontSize: pixels * 0.8 }}>A</span>,
        }))}
        value={settings.reader_font_size}
        onChange={(reader_font_size) => onChange({ reader_font_size })}
      />
      <h3>Font</h3>
      <Segments
        label="Font"
        className="segments segments--fill"
        options={fonts.map(({ value, label, family }) => ({
          value,
          label,
          show: <span style={{ fontFamily: family }}>{label}</span>,
        }))}
        value={settings.reader_font_family}
        onChange={(reader_font_family) => onChange({ reader_font_family })}
      />
      <h3>Colors</h3>
      <Segments
        label="Colors"
        className="segments segments--fill"
        options={colors}
        value={settings.reader_colors}
        onChange={(reader_colors) => onChange({ reader_colors })}
      />
    </div>
  );
}

export const DisplayMenu = (props: Props) => (
  <Popover
    label="Text and colors"
    buttonClass="icon-button pill"
    className="popover--end"
    button={<ALargeSmall />}
  >
    {() => <DisplayOptions {...props} />}
  </Popover>
);
