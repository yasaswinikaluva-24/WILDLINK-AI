"""Evidence-informed candidate intervention catalogue for WILDLINK AI Module 6.

Every catalogue entry frames recommendations as decision-support assessments
requiring domain and engineering review, without overclaiming guaranteed
collision elimination or recommending costly infrastructure without feasibility study.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InterventionTemplate:
    """Metadata template for a candidate wildlife-collision prevention assessment."""

    code: str
    category: str
    title: str
    description: str
    suggested_next_action: str
    standard_limitations: tuple[str, ...]
    is_major_infrastructure: bool = False


INTERVENTION_CATALOGUE: dict[str, InterventionTemplate] = {
    "wildlife_warning_signage_assessment": InterventionTemplate(
        code="wildlife_warning_signage_assessment",
        category="signage_and_awareness",
        title="Wildlife Warning Signage Assessment",
        description=(
            "Evaluate placement, visibility, and reflectivity of static or seasonal wildlife "
            "crossing warning signage along observed animal movement stretches."
        ),
        suggested_next_action=(
            "Conduct a roadside sightline audit with road-safety engineers to assess whether "
            "high-visibility warning signage is appropriate at entry/exit points of this segment."
        ),
        standard_limitations=(
            "Driver habituation can reduce static signage effectiveness over time; signage alone does not eliminate collision risk.",
        ),
    ),
    "speed_management_assessment": InterventionTemplate(
        code="speed_management_assessment",
        category="traffic_calming",
        title="Speed Management & Calming Assessment",
        description=(
            "Assess speed limits, traffic-calming measures, or temporal speed advisories where "
            "posted speeds interact with wildlife crossing activity."
        ),
        suggested_next_action=(
            "Review posted speed limits, braking sight distances, and night/dusk enforcement or "
            "advisory speed options with local traffic authorities."
        ),
        standard_limitations=(
            "Posted speed changes depend on compliance and enforcement; speed reduction improves reaction margin but does not guarantee zero collisions.",
        ),
    ),
    "wildlife_crossing_feasibility": InterventionTemplate(
        code="wildlife_crossing_feasibility",
        category="infrastructure_feasibility",
        title="Wildlife Crossing Structure Feasibility Assessment",
        description=(
            "Assess the ecological, engineering, and cost feasibility of dedicated wildlife "
            "underpasses, culverts, or overpasses along recurring crossing corridors."
        ),
        suggested_next_action=(
            "Commission a multi-season ecological and civil engineering feasibility study before "
            "committing capital expenditure to crossing structures."
        ),
        standard_limitations=(
            "Crossing structures are high-cost infrastructure that require rigorous ecological, terrain, and hydrological feasibility assessment prior to approval.",
        ),
        is_major_infrastructure=True,
    ),
    "fencing_feasibility_assessment": InterventionTemplate(
        code="fencing_feasibility_assessment",
        category="infrastructure_feasibility",
        title="Wildlife Fencing Feasibility & Maintenance Assessment",
        description=(
            "Evaluate whether targeted exclusion fencing—paired with safe crossing outlets and "
            "ongoing maintenance capacity—is appropriate without fragmenting habitat."
        ),
        suggested_next_action=(
            "Perform an ecological barrier-effect and maintenance-budget feasibility review with "
            "forest and highway engineers before proposing exclusion fencing."
        ),
        standard_limitations=(
            "Unmaintained fencing or fencing without safe crossing points can trap animals on roadways or sever migration corridors; requires feasibility study.",
        ),
        is_major_infrastructure=True,
    ),
    "habitat_movement_assessment": InterventionTemplate(
        code="habitat_movement_assessment",
        category="habitat_and_vegetation",
        title="Habitat Connectivity & Wildlife Movement Assessment",
        description=(
            "Survey roadside habitat edges, water sources, and seasonal animal movement routes "
            "intersecting this road corridor."
        ),
        suggested_next_action=(
            "Coordinate a field habitat walk and camera-trap transect review with wildlife "
            "biologists to confirm crossing pinch points."
        ),
        standard_limitations=(
            "Corridor habitat attributes alone indicate potential wildlife presence, not confirmed crossing frequency without field validation.",
        ),
    ),
    "nighttime_lighting_visibility_assessment": InterventionTemplate(
        code="nighttime_lighting_visibility_assessment",
        category="lighting_and_visibility",
        title="Night-Time Visibility & Road Lighting Assessment",
        description=(
            "Assess nocturnal/crepuscular driver visibility, reflector spacing, and wildlife-safe "
            "lighting options where low-light or foggy conditions coincide with animal activity."
        ),
        suggested_next_action=(
            "Inspect nighttime retro-reflective markers, fog-zone visibility, and ecological impact "
            "of any lighting changes during dusk/night hours."
        ),
        standard_limitations=(
            "Artificial road lighting can disorient or attract certain wildlife species; ecological lighting review is required before installation.",
        ),
    ),
    "seasonal_wildlife_monitoring": InterventionTemplate(
        code="seasonal_wildlife_monitoring",
        category="monitoring",
        title="Seasonal Wildlife Activity Monitoring",
        description=(
            "Establish periodic camera-upload reviews and ranger patrol logs across seasonal "
            "migration, monsoon, or dry-season waterhole movements."
        ),
        suggested_next_action=(
            "Schedule structured weekly image uploads and ranger patrol checks along this segment "
            "to build a verified multi-season baseline."
        ),
        standard_limitations=(
            "Monitoring improves situational awareness and future evidence quality but does not directly alter driver or animal behaviour.",
        ),
    ),
    "roadside_vegetation_management_assessment": InterventionTemplate(
        code="roadside_vegetation_management_assessment",
        category="habitat_and_vegetation",
        title="Roadside Vegetation & Sightline Management Assessment",
        description=(
            "Evaluate clearing dense invasive brush along road shoulders to improve driver-animal "
            "mutual visibility while avoiding habitat degradation."
        ),
        suggested_next_action=(
            "Conduct a roadside shoulder clearance and biodiversity review to identify blind curves "
            "where selective trimming could improve sightlines."
        ),
        standard_limitations=(
            "Vegetation trimming must balance driver visibility with avoiding removal of native shelter or encouraging palatable forage near traffic.",
        ),
    ),
    "community_awareness_measures": InterventionTemplate(
        code="community_awareness_measures",
        category="signage_and_awareness",
        title="Local Driver & Community Awareness Outreach",
        description=(
            "Engage local commuters, transit operators, and nearby communities regarding wildlife "
            "crossing windows and verified incident reporting."
        ),
        suggested_next_action=(
            "Share corridor safety advisories and reporting guidelines through local transport "
            "unions, checkposts, and forest community liaisons."
        ),
        standard_limitations=(
            "Outreach impact is difficult to quantify directly and should complement physical and monitoring assessments.",
        ),
    ),
    "hotspot_additional_monitoring": InterventionTemplate(
        code="hotspot_additional_monitoring",
        category="monitoring",
        title="Targeted Monitoring at Identified Hotspot Area",
        description=(
            "Increase structured observation and image-upload verification at clustered incident "
            "locations before committing to permanent road modifications."
        ),
        suggested_next_action=(
            "Deploy or audit roadside monitoring points near the identified spatial cluster to "
            "confirm species, peak crossing hours, and verified frequency."
        ),
        standard_limitations=(
            "Spatial hotspot clusters summarize past reported locations and do not prove future collision certainty.",
        ),
    ),
    "insufficient_evidence_advisory": InterventionTemplate(
        code="insufficient_evidence_advisory",
        category="advisory",
        title="Insufficient Evidence — Baseline Data Collection Advisory",
        description=(
            "Available verified collision records, wildlife detections, and contextual risk data "
            "are currently insufficient to justify specific road engineering interventions."
        ),
        suggested_next_action=(
            "Collect verified field surveys, image detections, or reviewed incident logs for this "
            "segment before selecting physical prevention measures."
        ),
        standard_limitations=(
            "Emitted because verified evidence is sparse; no infrastructure intervention is recommended without additional field data.",
        ),
    ),
}
