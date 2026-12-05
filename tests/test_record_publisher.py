from record_publisher import MatterIntake, choose_follow_up


def test_matter_with_deadline_enters_follow_up() -> None:
    matter = MatterIntake("matter-204", "client@example.test", "2026-11-15")

    assert choose_follow_up(matter) == "deadline-follow-up"
