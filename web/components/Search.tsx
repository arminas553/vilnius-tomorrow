"use client";
import {Search as SearchIcon, X} from "lucide-react";
import {useId, useMemo, useRef, useState} from "react";
import {type District, fold} from "./data";

/** Accessible combobox over the 21 official elderships (diacritic-insensitive). */
export default function Search({districts, value, onSelect}: {
  districts: District[]; value: string | null; onSelect: (id: string | null) => void;
}) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const current = districts.find(d => d.id === value);
  const matches = useMemo(() => {
    const q = fold(query.trim());
    const sorted = [...districts].sort((a, b) => a.name.localeCompare(b.name, "lt"));
    return q ? sorted.filter(d => fold(d.name).includes(q) || fold(d.official_name).includes(q)) : sorted;
  }, [districts, query]);
  const choose = (d: District) => { onSelect(d.id); setQuery(""); setOpen(false); input.current?.blur(); };
  return (
    <div className="search">
      <label htmlFor={`${id}-i`} className="sr-only">Search neighbourhoods (Vilnius elderships)</label>
      <SearchIcon size={16} aria-hidden className="search-icon" />
      <input id={`${id}-i`} ref={input} role="combobox" aria-expanded={open} aria-controls={`${id}-l`}
        aria-autocomplete="list" autoComplete="off" spellCheck={false}
        aria-activedescendant={open && matches[active] ? `${id}-o${matches[active].id}` : undefined}
        placeholder={current ? current.name : "Search a neighbourhood"} value={query}
        onChange={e => { setQuery(e.target.value); setOpen(true); setActive(0); }}
        onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={e => {
          if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setActive(a => Math.min(a + 1, matches.length - 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setActive(a => Math.max(a - 1, 0)); }
          else if (e.key === "Enter" && open && matches[active]) { e.preventDefault(); choose(matches[active]); }
          else if (e.key === "Escape") { setOpen(false); setQuery(""); }
        }} />
      {current && <button type="button" className="search-clear" aria-label={`Clear ${current.name}, show all Vilnius`}
        onClick={() => onSelect(null)}><X size={15} aria-hidden /></button>}
      {open && <div id={`${id}-l`} role="listbox" className="search-list" aria-label="Neighbourhoods">
        {matches.length === 0 && <div className="search-empty">No eldership matches “{query}”.</div>}
        {matches.map((d, i) => <div key={d.id} id={`${id}-o${d.id}`} role="option" tabIndex={-1} aria-selected={i === active}
          className={i === active ? "is-active" : undefined}
          onMouseDown={e => { e.preventDefault(); choose(d); }} onMouseEnter={() => setActive(i)}>
          <span>{d.name}</span><small lang="lt">{d.official_name}</small>
        </div>)}
      </div>}
    </div>
  );
}
