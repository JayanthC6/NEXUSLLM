import { Sun, Moon, Monitor } from 'lucide-react'
import { useTheme } from '../../context/useTheme'
import type { Theme } from '../../context/theme-context'

const choices = [
  { value: 'light', label: 'Light', Icon: Sun },
  { value: 'dark', label: 'Dark', Icon: Moon },
  { value: 'system', label: 'System', Icon: Monitor },
] as const

export function ThemeSwitcher() {
  const { theme, setTheme } = useTheme()
  return (
    <div className="theme-switcher" role="group" aria-label="Color theme">
      {choices.map(({ value, label, Icon }) => (
        <button key={value} type="button" aria-pressed={theme === value}
          className={theme === value ? 'theme-option selected' : 'theme-option'}
          onClick={() => setTheme(value as Theme)}>
          <Icon size={14} aria-hidden="true" />{label}
        </button>
      ))}
    </div>
  )
}
