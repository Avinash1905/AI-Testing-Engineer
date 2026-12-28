"""JUnit XML report reader and writer using stdlib ElementTree."""

from __future__ import annotations

from dataclasses import dataclass, field
import xml.etree.ElementTree as ET


@dataclass(frozen=True, slots=True)
class JUnitCase:
    """Single `<testcase>` entry in a JUnit XML report."""

    name: str
    classname: str = ""
    time_s: float = 0.0
    status: str = "passed"  # passed | failed | error | skipped
    message: str = ""
    failure_type: str = ""
    details: str = ""
    stdout: str = ""
    stderr: str = ""


@dataclass(slots=True)
class JUnitSuite:
    """Single `<testsuite>` collection of JUnit test cases."""

    name: str
    cases: list[JUnitCase] = field(default_factory=list)
    timestamp: str = ""
    properties: dict[str, str] = field(default_factory=dict)

    @property
    def tests(self) -> int:
        return len(self.cases)

    @property
    def failures(self) -> int:
        return sum(1 for c in self.cases if c.status == "failed")

    @property
    def errors(self) -> int:
        return sum(1 for c in self.cases if c.status == "error")

    @property
    def skipped(self) -> int:
        return sum(1 for c in self.cases if c.status == "skipped")

    @property
    def time_s(self) -> float:
        return round(sum(c.time_s for c in self.cases), 6)


@dataclass(slots=True)
class JUnitReport:
    """Top-level `<testsuites>` report aggregating one or more suites."""

    name: str = "aite-test-run"
    suites: list[JUnitSuite] = field(default_factory=list)

    @property
    def total_tests(self) -> int:
        return sum(s.tests for s in self.suites)

    @property
    def total_failures(self) -> int:
        return sum(s.failures for s in self.suites)

    @property
    def total_errors(self) -> int:
        return sum(s.errors for s in self.suites)

    @property
    def total_skipped(self) -> int:
        return sum(s.skipped for s in self.suites)

    @property
    def total_time_s(self) -> float:
        return round(sum(s.time_s for s in self.suites), 6)

    @property
    def passed(self) -> bool:
        return self.total_failures == 0 and self.total_errors == 0

    def iter_failures(self) -> list[JUnitCase]:
        """Return all failed or errored cases across all suites."""
        return [
            case
            for suite in self.suites
            for case in suite.cases
            if case.status in {"failed", "error"}
        ]


def parse_junit_xml(xml_text: str) -> JUnitReport:
    """Parse JUnit XML text containing `<testsuites>` or a single `<testsuite>`."""
    root = ET.fromstring(xml_text)
    if root.tag == "testsuites":
        report_name = root.attrib.get("name", "testsuites")
        suite_elements = list(root.findall("testsuite"))
    elif root.tag == "testsuite":
        report_name = root.attrib.get("name", "testsuite")
        suite_elements = [root]
    else:
        raise ValueError(f"Unexpected JUnit XML root element: <{root.tag}>")

    suites: list[JUnitSuite] = []
    for suite_elem in suite_elements:
        suites.append(_parse_suite(suite_elem))
    return JUnitReport(name=report_name, suites=suites)


def _parse_suite(elem: ET.Element) -> JUnitSuite:
    props: dict[str, str] = {}
    props_elem = elem.find("properties")
    if props_elem is not None:
        for prop in props_elem.findall("property"):
            key = prop.attrib.get("name")
            if key is not None:
                props[key] = prop.attrib.get("value", "")

    cases: list[JUnitCase] = []
    for case_elem in elem.findall("testcase"):
        cases.append(_parse_case(case_elem))

    return JUnitSuite(
        name=elem.attrib.get("name", "suite"),
        cases=cases,
        timestamp=elem.attrib.get("timestamp", ""),
        properties=props,
    )


def _parse_case(elem: ET.Element) -> JUnitCase:
    name = elem.attrib.get("name", "unknown")
    classname = elem.attrib.get("classname", "")
    raw_time = elem.attrib.get("time", "0")
    try:
        time_s = float(raw_time)
    except ValueError:
        time_s = 0.0

    status = "passed"
    message = ""
    failure_type = ""
    details = ""

    failure = elem.find("failure")
    error = elem.find("error")
    skipped = elem.find("skipped")

    if failure is not None:
        status = "failed"
        message = failure.attrib.get("message", "")
        failure_type = failure.attrib.get("type", "AssertionError")
        details = (failure.text or "").strip()
    elif error is not None:
        status = "error"
        message = error.attrib.get("message", "")
        failure_type = error.attrib.get("type", "Error")
        details = (error.text or "").strip()
    elif skipped is not None:
        status = "skipped"
        message = skipped.attrib.get("message", "")
        details = (skipped.text or "").strip()

    stdout_elem = elem.find("system-out")
    stderr_elem = elem.find("system-err")

    return JUnitCase(
        name=name,
        classname=classname,
        time_s=time_s,
        status=status,
        message=message,
        failure_type=failure_type,
        details=details,
        stdout=(stdout_elem.text or "").strip() if stdout_elem is not None else "",
        stderr=(stderr_elem.text or "").strip() if stderr_elem is not None else "",
    )


def render_junit_xml(report: JUnitReport, pretty: bool = True) -> str:
    """Serialize a JUnitReport into valid JUnit XML."""
    root = ET.Element(
        "testsuites",
        attrib={
            "name": report.name,
            "tests": str(report.total_tests),
            "failures": str(report.total_failures),
            "errors": str(report.total_errors),
            "skipped": str(report.total_skipped),
            "time": f"{report.total_time_s:.3f}",
        },
    )

    for suite in report.suites:
        suite_attrib = {
            "name": suite.name,
            "tests": str(suite.tests),
            "failures": str(suite.failures),
            "errors": str(suite.errors),
            "skipped": str(suite.skipped),
            "time": f"{suite.time_s:.3f}",
        }
        if suite.timestamp:
            suite_attrib["timestamp"] = suite.timestamp
        suite_elem = ET.SubElement(root, "testsuite", attrib=suite_attrib)

        if suite.properties:
            props_elem = ET.SubElement(suite_elem, "properties")
            for key, value in sorted(suite.properties.items()):
                ET.SubElement(props_elem, "property", attrib={"name": key, "value": value})

        for case in suite.cases:
            case_elem = ET.SubElement(
                suite_elem,
                "testcase",
                attrib={
                    "name": case.name,
                    "classname": case.classname,
                    "time": f"{case.time_s:.3f}",
                },
            )
            if case.status == "failed":
                node = ET.SubElement(
                    case_elem,
                    "failure",
                    attrib={"message": case.message, "type": case.failure_type or "Failure"},
                )
                if case.details:
                    node.text = case.details
            elif case.status == "error":
                node = ET.SubElement(
                    case_elem,
                    "error",
                    attrib={"message": case.message, "type": case.failure_type or "Error"},
                )
                if case.details:
                    node.text = case.details
            elif case.status == "skipped":
                node = ET.SubElement(
                    case_elem,
                    "skipped",
                    attrib={"message": case.message},
                )
                if case.details:
                    node.text = case.details
            if case.stdout:
                out = ET.SubElement(case_elem, "system-out")
                out.text = case.stdout
            if case.stderr:
                err = ET.SubElement(case_elem, "system-err")
                err.text = case.stderr

    if pretty:
        ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(
        root, encoding="unicode"
    )
