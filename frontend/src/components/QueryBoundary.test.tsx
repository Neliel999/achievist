import { act, render, screen } from "@testing-library/react";
import { QueryClient, useQuery } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { appQueryDefaults, createQueryWrapper } from "../lib/queryClient";
import { QueryBoundary } from "./QueryBoundary";

/** A real query behind the boundary, so tests drive its cache like a page does. */
function BoundaryQuery({
  queryKey,
  fetcher,
}: {
  queryKey: string[];
  fetcher: () => Promise<string>;
}) {
  const query = useQuery({ queryKey, queryFn: fetcher });
  return (
    <QueryBoundary
      isPending={query.isPending}
      isError={query.isError}
      error={query.error}
      data={query.data}
      fallback="Could not load data."
      className="py-2"
      warningClassName="mb-1"
    >
      {(data) => <div>content: {data}</div>}
    </QueryBoundary>
  );
}

describe("QueryBoundary decision tree", () => {
  it("renders the default loading view while pending with no data, without calling children", () => {
    const children = vi.fn(() => <div>should not render</div>);
    render(
      <QueryBoundary
        isPending
        isError={false}
        error={null}
        data={undefined}
        fallback="Could not load data."
      >
        {children}
      </QueryBoundary>,
    );

    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(screen.queryByText("should not render")).not.toBeInTheDocument();
    expect(children).not.toHaveBeenCalled();
  });

  it("renders a caller-supplied loading view (skeleton) instead of the default", () => {
    render(
      <QueryBoundary
        isPending
        isError={false}
        error={null}
        data={undefined}
        fallback="Could not load data."
        loading={<div>skeleton rows</div>}
      >
        {() => <div>content</div>}
      </QueryBoundary>,
    );

    expect(screen.getByText("skeleton rows")).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
  });

  it("renders a full error with role=alert on first-load failure", () => {
    const children = vi.fn(() => <div>content</div>);
    render(
      <QueryBoundary
        isPending={false}
        isError
        error={new ApiError(503, "Server unavailable")}
        data={undefined}
        fallback="Could not load data."
      >
        {children}
      </QueryBoundary>,
    );

    expect(screen.getByRole("alert")).toHaveTextContent("Server unavailable");
    expect(children).not.toHaveBeenCalled();
  });

  it("falls back to the caller's message for non-ApiError failures", () => {
    render(
      <QueryBoundary
        isPending={false}
        isError
        error={new Error("socket hang up")}
        data={undefined}
        fallback="Could not load data."
      >
        {() => <div>content</div>}
      </QueryBoundary>,
    );

    expect(screen.getByRole("alert")).toHaveTextContent("Could not load data.");
    expect(screen.queryByText("socket hang up")).not.toBeInTheDocument();
  });

  it("keeps cached content AND warns when a background refetch fails", async () => {
    const client = new QueryClient({ defaultOptions: appQueryDefaults });
    const fetcher = vi.fn<() => Promise<string>>().mockResolvedValueOnce("cached payload");
    render(<BoundaryQuery queryKey={["boundary-test"]} fetcher={fetcher} />, {
      wrapper: createQueryWrapper(client),
    });
    expect(await screen.findByText("content: cached payload")).toBeInTheDocument();

    fetcher.mockRejectedValueOnce(new ApiError(500, "refetch failed"));
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["boundary-test"] });
    });

    expect(screen.getByText("content: cached payload")).toBeInTheDocument();
    expect(await screen.findByText("Couldn't refresh — showing cached data.")).toBeInTheDocument();
    expect(screen.queryByText("refetch failed")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("passes defined data through, including empty arrays, as content", () => {
    const children = vi.fn((items: string[]) => <div>items: {items.length}</div>);
    render(
      <QueryBoundary
        isPending={false}
        isError={false}
        error={null}
        data={[]}
        fallback="Could not load data."
      >
        {children}
      </QueryBoundary>,
    );

    expect(screen.getByText("items: 0")).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
    expect(children).toHaveBeenCalledWith([]);
  });

  it("treats falsy defined data (empty string) as content, not as missing", () => {
    render(
      <QueryBoundary
        isPending={false}
        isError={false}
        error={null}
        data={""}
        fallback="Could not load data."
      >
        {(value) => <div>value length: {value.length}</div>}
      </QueryBoundary>,
    );

    expect(screen.getByText("value length: 0")).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
  });

  it("keeps showing cached content while a background refetch is pending", () => {
    render(
      <QueryBoundary
        isPending
        isError={false}
        error={null}
        data={"stale but usable"}
        fallback="Could not load data."
      >
        {(data) => <div>content: {data}</div>}
      </QueryBoundary>,
    );

    expect(screen.getByText("content: stale but usable")).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
  });
});
