// Command palette (Ctrl+K or Cmd+K): go to a page, open a pending alert, switch the theme...
// Arrow keys move, Enter runs, Escape closes.
import { useEffect, useMemo, useRef, useState } from 'react';
import { CornerDownLeft, Search } from 'lucide-react';

function normalize(text) {
  return text
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
}

// Keeps the commands whose label or keywords contain every word typed (accents ignored).
export function filterCommands(commands, query) {
  const words = normalize(query).split(/\s+/).filter(Boolean);
  if (words.length === 0) return commands;
  return commands.filter((c) => {
    const text = normalize(`${c.label} ${c.group} ${c.keywords ?? ''}`);
    return words.every((w) => text.includes(w));
  });
}

export default function CommandPalette({ commands, onClose }) {
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const listRef = useRef(null);
  const shown = useMemo(() => filterCommands(commands, query), [commands, query]);

  useEffect(() => setActive(0), [query]);
  useEffect(() => {
    listRef.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  const run = (command) => {
    onClose();
    command.run();
  };

  const onKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, shown.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter' && shown[active]) {
      e.preventDefault();
      run(shown[active]);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      onClose();
    }
  };

  let lastGroup = null;
  return (
    <div className="modal-backdrop cmdk-backdrop" onClick={onClose}>
      <div className="cmdk" role="dialog" aria-modal="true" aria-label="Palette de commandes" onClick={(e) => e.stopPropagation()}>
        <div className="cmdk-search">
          <Search size={18} aria-hidden="true" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder="Aller à une page, ouvrir une alerte, changer le thème…"
            aria-label="Rechercher une commande"
            role="combobox"
            aria-expanded="true"
            aria-controls="cmdk-list"
            aria-activedescendant={shown[active] ? `cmdk-${shown[active].id}` : undefined}
          />
          <kbd>Échap</kbd>
        </div>
        <ul className="cmdk-list" id="cmdk-list" role="listbox" ref={listRef}>
          {shown.length === 0 && <li className="cmdk-group">Aucune commande ne correspond.</li>}
          {shown.map((c, i) => {
            const header = c.group !== lastGroup ? c.group : null;
            lastGroup = c.group;
            const Icon = c.icon;
            return (
              <li key={c.id} role="presentation">
                {header && (
                  <div className="cmdk-group" aria-hidden="true">
                    {header}
                  </div>
                )}
                <div
                  id={`cmdk-${c.id}`}
                  role="option"
                  aria-selected={i === active}
                  className="cmdk-item"
                  onMouseMove={() => setActive(i)}
                  onClick={() => run(c)}
                >
                  {Icon && <Icon size={17} aria-hidden="true" />}
                  {c.label}
                  {c.hint && <span className="hint">{c.hint}</span>}
                </div>
              </li>
            );
          })}
        </ul>
        <div className="cmdk-foot" aria-hidden="true">
          <span>
            <kbd>↑</kbd> <kbd>↓</kbd> naviguer
          </span>
          <span>
            <kbd>
              <CornerDownLeft size={11} />
            </kbd>{' '}
            ouvrir
          </span>
          <span>
            <kbd>Ctrl</kbd> <kbd>K</kbd> ouvrir ou fermer
          </span>
        </div>
      </div>
    </div>
  );
}
