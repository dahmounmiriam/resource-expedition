"use client";

import { useEffect, useReducer } from "react";
import { api } from "./api";
import { emptyView, reduce, type GameView } from "./game";
import { hello, RECORDED } from "./recording";
import type { LiveMessage } from "./types";

/** Follows one game over a WebSocket. A reconnect starts from a full picture, so nothing is missed. */
export function useGame(id: string | null): GameView {
  const [view, dispatch] = useReducer(reduce, emptyView);

  useEffect(() => {
    dispatch({ type: "clear" });
    if (!id) return;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout>;
    let wait = 500;
    let done = false;

    if (RECORDED) {
      hello().then((message) => !done && dispatch(message), () => !done && dispatch({ type: "connection", connection: "lost" }));
      return () => {
        done = true;
      };
    }

    function connect() {
      socket = new WebSocket(api.liveUrl(id!));
      socket.onmessage = (event) => {
        wait = 500;
        dispatch(JSON.parse(event.data) as LiveMessage);
      };
      socket.onclose = (event) => {
        if (done) return;
        if (event.code === 4404) return dispatch({ type: "connection", connection: "missing" });
        dispatch({ type: "connection", connection: "lost" });
        timer = setTimeout(connect, wait);
        wait = Math.min(wait * 2, 5000);
      };
    }
    connect();
    return () => {
      done = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [id]);

  return view;
}
