"use client";

import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from "@tanstack/react-query";
import { useToast } from "@/components/ui";
import { api, message, type S } from "./api";

export type Page<T> = { items: T[]; total: number; limit: number; offset: number };

export function useApi<T>(path: string | null, options: Omit<UseQueryOptions<T>, "queryKey" | "queryFn" | "enabled"> = {}) {
  return useQuery<T>({ queryKey: [path], queryFn: ({ signal }) => api<T>(path!, { signal }), enabled: path !== null, ...options });
}

/** A change to the server. On success every list and record on screen is loaded again. */
export function useSend<T = unknown, V = void>(send: (v: V) => Promise<T>, done?: { text?: string | ((data: T) => string); then?: (data: T) => void; quiet?: boolean }) {
  const client = useQueryClient();
  const toast = useToast();
  return useMutation<T, unknown, V>({
    mutationFn: send,
    onSuccess: async (data) => {
      await client.invalidateQueries();
      if (done?.text) toast(typeof done.text === "string" ? done.text : done.text(data));
      done?.then?.(data);
    },
    onError: (e) => { if (!done?.quiet) toast(message(e), "bad"); },
  });
}

export const useMe = () => useApi<S<"MeOut">>("/me", { staleTime: 30_000, retry: false });

export function useProject(id: string) {
  const query = useApi<S<"ProjectOut">>(`/projects/${id}`, { staleTime: 30_000 });
  const can = (what: string) => query.data?.capabilities?.includes(what) ?? false;
  return { ...query, can };
}

/** Metric keys as people write them. The catalogue comes from the backend. */
export function useMetrics(project: string) {
  const query = useApi<S<"MetricOut">[]>(`/projects/${project}/metrics`, { staleTime: Infinity });
  const find = (key: string) => query.data?.find((m) => m.key === key);
  return { list: query.data ?? [], find, name: (key: string) => find(key)?.name ?? key, isFraction: (key: string) => find(key)?.unit === "fraction" };
}
