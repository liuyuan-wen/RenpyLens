import { useEffect, useRef, useState } from "react";
import { Loader2, Search } from "lucide-react";
import type { MediaMatch } from "../../../../packages/protocol";
import { call, subscribe } from "../../api";
import { useText } from "../../state";
import { Button, ErrorState, Input } from "../../ui";

type Provider = string;
type SearchResult = {
  provider: Provider;
  pending: boolean;
  matches: MediaMatch[];
  error?: string;
};

function searchProviders(query: string, available: Provider[]): Provider[] {
  if (/^https:\/\/(?:www\.)?vndb\.org\/v\d+(?:[/?#]|$)/i.test(query))
    return available.filter(id=>id==="vndb");
  if (/^https:\/\/store\.steampowered\.com\/app\/\d+(?:[/?#]|$)/i.test(query))
    return available.filter(id=>id==="steam");
  return available;
}

export default function MediaMatcher({
  gameId,
  title,
  bindings,
  disabled,
  onBind,
}: {
  gameId: string;
  title: string;
  bindings: MediaMatch[];
  disabled: boolean;
  onBind: (match: MediaMatch) => Promise<unknown>;
}) {
  const t = useText();
  const [term, setTerm] = useState(title);
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const sequence = useRef(0);
  const [providers,setProviders] = useState<{id:string;name:string}[]>([]);
  const [providerError,setProviderError]=useState("");
  useEffect(()=>{
    let active=true,off:(()=>void)|undefined;
    const refresh=()=>void call("games.media.providers").then(rows=>{if(active){setProviders(rows);setProviderError("");}}).catch(reason=>active&&setProviderError(String(reason)));
    refresh();
    void subscribe((...[method])=>{if(method==='plugins.lifecycle'){sequence.current++;setResults(null);refresh();}}).then(release=>{if(active)off=release;else release();});
    return ()=>{active=false;off?.();};
  },[gameId]);
  useEffect(
    () => () => {
      sequence.current++;
    },
    [gameId],
  );
  const searching = results?.some((result) => result.pending) ?? false;
  const search = async () => {
    const query = term.trim();
    if (disabled || searching || !query) return;
    const current = ++sequence.current;
    const available = searchProviders(query, providers.map(row=>row.id));
    setResults(
      available.map((provider) => ({ provider, pending: true, matches: [] })),
    );
    const update = (result: SearchResult) => {
      if (sequence.current !== current) return;
      setResults(
        (old) =>
          old?.map((value) =>
            value.provider === result.provider ? result : value,
          ) ?? null,
      );
    };
    await Promise.allSettled(
      available.map(async (provider) => {
        try {
          const { matches } = await call("games.media.search", {
            game_id: gameId,
            provider,
            query,
          });
          update({ provider, pending: false, matches });
        } catch (error) {
          update({
            provider,
            pending: false,
            matches: [],
            error: String(error),
          });
        }
      }),
    );
  };
  return (
    <form
      className="media-match"
      onSubmit={(event) => {
        event.preventDefault();
        void search();
      }}
    >
      <div className="media-match-query">
        <Input
          value={term}
          disabled={disabled}
          autoFocus
          onChange={(event) => {
            sequence.current++;
            setTerm(event.target.value);
            setResults(null);
          }}
          aria-label={t("media.search")}
          placeholder={t("media.search")}
        />
        <Button
          type="submit"
          disabled={disabled || searching || !term.trim()}
          aria-busy={searching}
        >
          <Search size={14} />
          {t("media.search_action")}
        </Button>
      </div>
      {providerError && <ErrorState message={providerError}/>}
      {results?.map((result) => (
        <section
          className="media-match-source"
          key={result.provider}
          aria-label={providers.find(row=>row.id===result.provider)?.name??result.provider}
        >
          <div className="media-match-source-heading">
            <h3>{providers.find(row=>row.id===result.provider)?.name??result.provider}</h3>
            {result.pending && (
              <span role="status">
                <Loader2 size={14} className="spin" />
                {t("media.searching")}
              </span>
            )}
          </div>
          {result.error ? (
            <ErrorState message={result.error} />
          ) : (
            <>
              {!result.pending && !result.matches.length && (
                <p className="media-match-empty">{t("media.not_found")}</p>
              )}
              {result.matches.map((match) => {
                const bound = bindings.some(
                  (binding) =>
                    binding.provider === match.provider &&
                    binding.external_id === match.external_id &&
                    binding.confirmed,
                );
                return (
                  <div className="media-match-result" key={match.external_id}>
                    <span>
                      {match.title}
                      <small>
                        {[match.external_id, match.developers.join(", ")]
                          .filter(Boolean)
                          .join(" · ")}
                      </small>
                    </span>
                    <Button
                      disabled={disabled || bound}
                      onClick={() => void onBind(match)}
                    >
                      {t(bound ? "media.bound" : "media.bind")}
                    </Button>
                  </div>
                );
              })}
            </>
          )}
        </section>
      ))}
    </form>
  );
}
