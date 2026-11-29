import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { call } from "../../api";
import { useApplication, useText } from "../../state";
import { Button, ErrorState, Loading } from "../../ui";
import type { GameDetails } from "../../../../packages/protocol";

const HISTORY_PAGE_SIZE = 20;

export function usePlaytimeFormat() {
  const t = useText();
  const { data: application } = useApplication();
  const duration = (seconds: number) =>
    new Intl.NumberFormat(application?.locale.replace("_", "-"), {
      maximumFractionDigits: 1,
    }).format(seconds / 3600) +
    " " +
    t("details.hours");
  const date = (value: number) =>
    value
      ? new Date(value * 1000).toLocaleString(
          application?.locale.replace("_", "-"),
        )
      : t("library.no_record");
  return { duration, date };
}

export default function PlaytimePanel({
  workId,
  version,
  data,
}: {
  workId: string;
  version: string;
  data: GameDetails;
}) {
  const t = useText();
  const { duration, date } = usePlaytimeFormat();
  const game = data.selected;
  const [sessionOffset, setSessionOffset] = useState(0);
  const history = useQuery({
    queryKey: ["playtime", workId, version, sessionOffset],
    queryFn: () =>
      call("games.playtime", {
        work_id: workId,
        game_id: game?.game_id || "",
        offset: sessionOffset,
        limit: HISTORY_PAGE_SIZE,
      }),
    enabled: sessionOffset > 0,
  });
  const records = sessionOffset ? history.data : data.playtime;
  const total = records?.session_count ?? data.playtime.session_count;
  return (
    <section className="game-detail-panel">
      <dl className="game-detail-facts">
        <div>
          <dt>{t("details.first_played")}</dt>
          <dd>{date(data.playtime.first_at)}</dd>
        </div>
        <div>
          <dt>{t("details.last_played")}</dt>
          <dd>{date(data.playtime.last_at)}</dd>
        </div>
      </dl>
      <h2>{t("details.daily")}</h2>
      {data.playtime.days.length > 0 && (
        <div className="game-detail-days">
          {data.playtime.days.map((day) => (
            <div key={day.day}>
              <span>{day.day}</span>
              <meter
                min={0}
                max={Math.max(...data.playtime.days.map((d) => d.seconds), 1)}
                value={day.seconds}
                aria-label={day.day}
              />
              <span>{duration(day.seconds)}</span>
            </div>
          ))}
        </div>
      )}
      <h2>{t("details.sessions")}</h2>
      {history.error && (
        <ErrorState
          message={String(history.error)}
          retry={() => void history.refetch()}
        />
      )}
      {sessionOffset && history.isPending ? (
        <Loading />
      ) : (
        records?.sessions.map((session) => (
          <div className="game-detail-session" key={session.id}>
            <span>{date(session.started_at)}</span>
            <span>
              {session.version ||
                data.versions.find((v) => v.game_id === session.game_id)?.title}
              {session.removed ? ` · ${t("details.removed")}` : ""}
            </span>
            <strong>{duration(session.seconds)}</strong>
          </div>
        ))
      )}
      {total > HISTORY_PAGE_SIZE && (
        <div className="game-detail-actions">
          <Button
            disabled={sessionOffset === 0 || history.isFetching}
            onClick={() =>
              setSessionOffset((n) => Math.max(0, n - HISTORY_PAGE_SIZE))
            }
          >
            {t("details.previous")}
          </Button>
          <span aria-live="polite">
            {Math.floor(sessionOffset / HISTORY_PAGE_SIZE) + 1} /{" "}
            {Math.ceil(total / HISTORY_PAGE_SIZE)}
          </span>
          <Button
            disabled={
              sessionOffset + HISTORY_PAGE_SIZE >= total || history.isFetching
            }
            onClick={() => setSessionOffset((n) => n + HISTORY_PAGE_SIZE)}
          >
            {t("details.next")}
          </Button>
        </div>
      )}
    </section>
  );
}
