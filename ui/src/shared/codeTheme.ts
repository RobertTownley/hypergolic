import { oneDark } from "react-syntax-highlighter/dist/esm/styles/prism";

export const codeTheme = {
  ...oneDark,
  'pre[class*="language-"]': {
    ...oneDark['pre[class*="language-"]'],
    background: "var(--color-bg-base)",
  },
  'code[class*="language-"]': {
    ...oneDark['code[class*="language-"]'],
    background: "none",
  },
};
