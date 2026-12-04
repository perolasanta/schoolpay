from decimal import Decimal

import pytest

from app.services.report_calc_service import compute_arm_results, round_half_up
from app.services.grade_scale_service import grade_for, validate_bands

BANDS = [
    {"min_percent": "0", "max_percent": "39.99", "grade": "F", "descriptor": "Fail", "sort_order": 1},
    {"min_percent": "40", "max_percent": "44.99", "grade": "E", "descriptor": "Pass", "sort_order": 2},
    {"min_percent": "45", "max_percent": "49.99", "grade": "D", "descriptor": "Fair", "sort_order": 3},
    {"min_percent": "50", "max_percent": "59.99", "grade": "C", "descriptor": "Good", "sort_order": 4},
    {"min_percent": "60", "max_percent": "69.99", "grade": "B", "descriptor": "Very Good", "sort_order": 5},
    {"min_percent": "70", "max_percent": "100", "grade": "A", "descriptor": "Excellent", "sort_order": 6},
]


def make_data(students, subjects, scores, decimals=1, bands=None):
    return {
        "students": students, "subjects": subjects, "scores": scores,
        "bands": bands if bands is not None else validate_bands(BANDS),
        "decimals": decimals,
    }


ONE_SUBJECT = [{
    "id": "sub1", "name": "Maths",
    "components": [
        {"id": "c1", "name": "CA1", "max_score": "20"},
        {"id": "c2", "name": "Exam", "max_score": "30"},
    ],
}]


def test_total_and_percent_with_different_component_maximums():
    result = compute_arm_results(make_data(
        [{"id": "s1", "full_name": "Ada", "admission_number": "A1"}],
        ONE_SUBJECT,
        [
            {"student_id": "s1", "subject_id": "sub1", "component_id": "c1", "score": "10"},
            {"student_id": "s1", "subject_id": "sub1", "component_id": "c2", "score": "15"},
        ],
    ))
    subject = result["students"][0]["subjects"][0]
    assert subject["total"] == "25"
    assert subject["percent"] == "50.0"
    assert result["students"][0]["total"] == "25"
    assert result["subjects"][0]["class_average"] == "50.0"


@pytest.mark.parametrize("score,grade,descriptor", [
    ("69.99", "B", "Very Good"),
    ("70", "A", "Excellent"),
    ("0", "F", "Fail"),
    ("100", "A", "Excellent"),
])
def test_exact_grade_boundaries_use_full_precision(score, grade, descriptor):
    result = compute_arm_results(make_data(
        [{"id": "s1", "full_name": "Ada"}],
        [{"id": "sub1", "name": "Maths", "components": [
            {"id": "c1", "name": "Exam", "max_score": "100"}
        ]}],
        [{"student_id": "s1", "subject_id": "sub1", "component_id": "c1", "score": score}],
    ))
    subject = result["students"][0]["subjects"][0]
    assert subject["grade"] == grade
    assert subject["descriptor"] == descriptor
    assert grade_for(validate_bands(BANDS), score)["grade"] == grade


def test_display_rounding_does_not_change_grade():
    result = compute_arm_results(make_data(
        [{"id": "s1", "full_name": "Ada"}],
        [{"id": "sub1", "name": "Maths", "components": [
            {"id": "c1", "name": "Exam", "max_score": "100"}
        ]}],
        [{"student_id": "s1", "subject_id": "sub1", "component_id": "c1", "score": "69.99"}],
        decimals=1,
    ))
    subject = result["students"][0]["subjects"][0]
    assert subject["percent"] == "70.0"  # display rounding
    assert subject["grade"] == "B"       # full precision


@pytest.mark.parametrize("value,decimals,expected", [
    ("1.25", 1, Decimal("1.3")),
    ("1.24", 1, Decimal("1.2")),
    ("1.005", 2, Decimal("1.01")),
    ("2.5", 0, Decimal("3")),
    ("-1.25", 1, Decimal("-1.3")),
])
def test_round_half_up(value, decimals, expected):
    assert round_half_up(value, decimals) == expected


def test_ties_share_position_and_next_position_skips():
    students = [{"id": f"s{i}", "full_name": f"Student {i}"} for i in (1, 2, 3)]
    scores = []
    for index, value in enumerate(("80", "80", "70"), start=1):
        scores.append({
            "student_id": f"s{index}", "subject_id": "sub1",
            "component_id": "c1", "score": value,
        })
    result = compute_arm_results(make_data(
        students,
        [{"id": "sub1", "name": "Maths", "components": [
            {"id": "c1", "name": "Exam", "max_score": "100"}
        ]}],
        scores,
    ))
    assert [row["position"] for row in result["students"]] == [1, 1, 3]
    positions = result["subjects"][0]["positions"]
    assert positions == {"s1": 1, "s2": 1, "s3": 3}


def test_incomplete_student_keeps_entered_results_but_has_no_position():
    result = compute_arm_results(make_data(
        [
            {"id": "s1", "full_name": "Complete"},
            {"id": "s2", "full_name": "Incomplete"},
        ],
        ONE_SUBJECT,
        [
            {"student_id": "s1", "subject_id": "sub1", "component_id": "c1", "score": "10"},
            {"student_id": "s1", "subject_id": "sub1", "component_id": "c2", "score": "20"},
            {"student_id": "s2", "subject_id": "sub1", "component_id": "c1", "score": "8"},
        ],
    ))
    incomplete = [row for row in result["students"] if row["student_id"] == "s2"][0]
    assert incomplete["subjects"][0]["total"] == "8"
    assert incomplete["subjects"][0]["percent"] is None
    assert incomplete["subjects"][0]["position"] is None
    assert incomplete["position"] is None
    assert result["incomplete"][0]["missing"][0]["component"] == "Exam"
    assert result["complete_count"] == 1
    assert [row["position"] for row in result["students"] if row["complete"]] == [1]


def test_empty_arm():
    result = compute_arm_results(make_data([], ONE_SUBJECT, []))
    assert result["students"] == []
    assert result["number_in_class"] == 0
    assert result["incomplete"] == []
