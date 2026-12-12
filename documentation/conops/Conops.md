# Concept of Operations (CONOPS)

## 1. System Overview

The proposed AI-enabled Learning and Development (L&D) system is designed to identify employee skill gaps and generate personalised competency development plans.

The system will use employee information, including resumes, existing skills, job descriptions, performance feedback, project requirements, and learning history. It will compare an employee's current competencies against the skills required for a target role or assignment.

Based on the identified gaps, the system will recommend relevant learning resources, training activities, objective evaluation criteria, and suggested completion timelines. Human review and approval will ensure that AI-generated recommendations remain relevant, fair, and aligned with organisational requirements.

The system will support three major employee journeys:
- New-Hire Onboarding
- Internal Promotion and Role Growth
- Work-Stack and Assignment Shifts

## 2. User Personas

The system will support the following user personas:

**1. Employee / Learner**
- Provides personal skill information and learning preferences.
- Views identified skill gaps.
- Receives personalised learning recommendations.
- Tracks learning progress and completion status.

**2. L&D Partner**
- Reviews employee competency gaps and AI-generated learning plans.
- Approves, modifies, or requests changes to learning plans.
- Coordinates learning resources and monitors employee learning progress.
- Reviews training effectiveness and supports employees through development plans.

**3. Team Manager / Reporting Manager**
- Provides job requirements and role expectations.
- Shares relevant employee performance feedback.
- Validates skill requirements for projects and assignments.
- Reviews employee readiness for new responsibilities, while retaining responsibility for people decisions.

**4. HR Administrator**
- Maintains employee and organisational information.
- Manages role descriptions and competency frameworks.
- Monitors system-level reports and access permissions.

**5. SME Assessor (Subject Matter Expert)**
- Defines or validates practical assessment tasks relevant to a role, technology, or assignment.
- Reviews the employee's practical task or demonstration after training.
- Records assessment results against predefined competency criteria.
- Provides evidence-based feedback; does not make promotion or probation decisions through the system.

## 3. Employee Journeys

The system will support three primary employee journeys.

**1. New-Hire Onboarding**
- Collect employee resumes, relevant interview feedback, job descriptions, and practical responsibilities identified during the first week.
- Identify skills required for the assigned role.
- Compare the employee's existing skills with required competencies.
- Generate an onboarding learning plan.
- Track progress during the onboarding period and support practical assessment where required.

**2. Internal Promotion and Role Growth**
- Collect relevant existing employee skills, experience, and performance feedback.
- Identify the requirements of the target role.
- Compare existing competencies with target-role competencies.
- Identify skill gaps and generate a personalised development plan.
- Provide evidence to support a human-led readiness review; the system does not approve or reject promotions.

**3. Work-Stack and Assignment Shifts**
- Collect project, temporary assignment, or Proof of Concept (PoC) requirements.
- Identify the technical and functional skills required.
- Compare employee capabilities against assignment requirements.
- Recommend focused learning activities.
- Track readiness within the project timeline and adjust learning schedules when availability or project needs change.

## 4. Human-in-the-Loop Controls and Must-Not-Do Boundaries

The system will use human-in-the-loop controls to ensure responsible and reliable AI-assisted recommendations.

**Human review and governance controls**
- Managers and L&D Partners will review AI-generated skill-gap assessments and learning plans.
- Learning plans can be modified or approved by authorised personnel.
- SME Assessors will evaluate practical tasks after training using predefined criteria.
- Employees can provide feedback and request correction of inaccurate profile or skill information.
- Important employment decisions will remain under authorised human control.
- AI recommendations, changes, assessments, and approval activities will maintain an audit trail.
- Employee information will be protected through role-based access controls and organisational privacy policies.

**Must-not-do boundaries**
- The system must not automatically approve or reject promotions, determine probation outcomes, or make other consequential employment decisions.
- The system must not generate recommendations from inaccurate, incomplete, outdated, unverified, or otherwise unsuitable data without flagging the data-quality issue for review.
- The system must not penalise employees, lower their readiness scores, or treat them as less capable because they are on approved leave, working a different shift, or have limited availability due to their schedule.
- The system must not expose interview notes, sensitive feedback, or confidential employee information to users who do not have the appropriate role-based permission.
- The system must not treat an AI-generated score or recommendation as the sole basis for an employment decision.
- The system must not invent employee skills, assessment results, or evidence that is not present in the approved source data.

## 5. System Run Modes

The system will support three operating modes:

**1. Batch Mode**
- Processes employee profiles, competency data, and learning records in scheduled batches.
- Supports periodic skill-gap analysis, workforce-level reporting, and refresh of competency information.
- Flags missing, inconsistent, or outdated records for review rather than silently using them.

**2. On-Demand Mode**
- Runs when an authorised user requests an assessment or learning plan for an employee, target role, or assignment.
- Generates an updated skill-gap analysis and personalised recommendations using the available approved data.
- Allows the employee, L&D Partner, or authorised manager to review the output.

**3. Event-Driven Mode**
- Runs when a relevant event occurs, such as a new-hire joining, role or assignment change, new PoC brief, learning completion, assessment result, or change in employee availability.
- Recalculates affected recommendations or schedules and records the trigger and resulting update.
- Updates learning timelines when leave, shift schedules, project deadlines, or other availability changes are received from authorised sources.

The three employee journeys described in Section 3 (New-Hire Onboarding, Internal Promotion and Role Growth, and Work-Stack and Assignment Shifts) are use cases supported within these run modes; they are not separate run modes.
The system will execute the following functional steps within the three operating modes:

1. **Recommendation Generation:** Analyse competency gaps and generate personalised recommendations.
2. **Learning Plan Generation:** Create prerequisite-ordered learning plans based on role requirements and employee availability.
3. **Monitoring and Evaluation:** Track learning progress, assessment results, and schedule changes, and update recommendations when required.

## 6. Success Metrics

The system's effectiveness will be measured using business, AI, and system metrics. The following are proposed initial targets for the prototype and should be validated with project stakeholders against the available data.

**A. Business Metrics**

- Reduction in identified employee skill gaps over the development period.
- Target: Achieve at least a 20% reduction in identified skill gaps for employees completing their recommended learning plans.
- Reduction in time required for new-hire onboarding.
- Learning plan completion rate, with an initial target of at least 80%.
- Improvement in post-training competency assessment scores.
- Employee readiness for new roles and assignments, based on documented human and SME assessments.
- Employee and manager satisfaction with learning plans and recommendations.

**B. AI Metrics**

- Accuracy of AI-generated skill-gap identification, measured against SME-validated assessments, with an initial target of at least 85%.
- Relevance of recommended learning resources to identified skill gaps and job requirements.
- Recommendation acceptance or modification rate recorded by L&D Partners and managers.
- Fairness checks comparing recommendation outcomes for employees on approved leave or different shifts with comparable employees.
- Leave or shift status must not create an adverse disadvantage in skill-gap assessments, employee readiness scores, or learning recommendations.
- AI-generated recommendations must be explainable and supported by available employee and organisational data.

**C. System Metrics**

- Schedule-update time: Process an authorised availability or schedule-change event and reflect the updated learning timeline within **5 seconds** in the prototype target environment.
- Audit-trail coverage: Record **100% of material recommendation, schedule, assessment, and approval changes**, including timestamps, actions, and authorised actors or system sources.
- Access-control effectiveness: Zero unauthorised access to interview notes or other restricted employee information in role-based access tests.
- Data-quality monitoring: Identify and flag missing, inconsistent, or outdated input records before they are used for recommendations.
- System availability and successful processing rate for supported batch, on-demand, and event-driven operations.


## 7. Data Sources

The system will use structured and unstructured data sources. Access will be role-based and limited to information required for the relevant workflow.

**A. Structured Data Sources**

The system will use the following structured data sources:

- **Job Descriptions (JDs):** Define job roles, responsibilities, required skills, and competency expectations.
- **Employee Skill Matrices:** Provide employee skill levels, proficiency ratings, and role-specific competency requirements.
- **Leave Records:** Provide approved employee leave information to support fair learning schedules.
- **Shift Logs:** Provide employee work shifts and availability to plan learning activities without disrupting work schedules.
- **Employee and Team Calendars:** Provide training schedules, meetings, project timelines, deadlines, and assignment availability.
- **Learning Records:** Provide information about completed courses, training activities, and previous learning progress.
- **Assessment Results:** Provide recorded competency assessment scores and practical evaluation outcomes.

**B. Unstructured Data Sources**

The system will use the following unstructured data sources to extract relevant employee skills, experience, competencies, and development needs:

- **Employee Resumes:** Provide information about employee qualifications, educational background, work experience, and technical skills.
- **Interview Feedback:** Provide observations, interview notes, and feedback about candidate skills and competencies. Access will be restricted to authorised roles.
- **Week-1 Onboarding Notes:** Capture initial employee observations, onboarding progress, and early skill assessments.
- **Performance Appraisals:** Provide employee performance feedback, strengths, improvement areas, and development needs.
- **360-Degree Feedback:** Provide feedback from managers, peers, and other relevant stakeholders to understand employee competencies.
- **Proof of Concept (PoC) Briefs:** Describe project objectives, technical requirements, expected competencies, and skills needed for PoC assignments.

**C. Data Usage and Governance**

- Data will be collected only from authorised organisational sources.
- Data quality checks will identify missing, outdated, or inconsistent information.
- Role-based access controls will protect confidential employee information.
- Leave and shift information will be considered when generating fair learning schedules.
- Unstructured data will be processed to extract relevant skills and competency information.

Data quality, relevance, recency, access permissions, and employee privacy must be checked before these sources are used. Leave and shift information must be used for scheduling and availability only, not as a negative indicator of employee capability or commitment.
