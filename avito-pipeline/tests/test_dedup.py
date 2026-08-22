import threading
import time

from avito_pipeline.dedup import MediaGroupBuffer


def test_message_without_group_id_flushes_immediately():
    buf = MediaGroupBuffer(flush_after=0.05)
    result = buf.add(None, "solo-message")
    assert result == ["solo-message"]


def test_album_parts_are_merged_into_one_flush():
    buf = MediaGroupBuffer(flush_after=0.05)
    results = []

    def send(part):
        r = buf.add("group-1", part)
        if r is not None:
            results.append(r)

    threads = [threading.Thread(target=send, args=(f"part-{i}",)) for i in range(3)]
    for t in threads:
        t.start()
        time.sleep(0.01)  # stagger arrival like real album delivery
    for t in threads:
        t.join()

    assert len(results) == 1  # exactly one flush for the whole album
    assert sorted(results[0]) == ["part-0", "part-1", "part-2"]
