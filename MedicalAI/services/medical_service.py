from modules.db_repository import execute_select_query, execute_non_query, execute_transaction_query, execute_non_query_returning, execute_non_query_many
from models.mediinfo import Mediinfo, VersionInfo, QA_RawData, Paper_RawData
from datetime import datetime, UTC
from datasets import load_dataset
from config import QA_DATASET_MODEL, PAPER_DATASET_MODEL
from modules.dicomdir_processor import process_dicom_zip, dicom_analyze_process
from modules.ai_processor import run_vlm_generator, run_llm_generator, embedding_api, rag_data_api
from services.rag_service import RAGService
from typing import Any
import matplotlib.pyplot as plt
import io, base64
import json
import hashlib

def _vlm_analyze(image_data_info: list[dict[str, Any]]):
    image_info_lines = []
    image_batches = []
    for data_info in image_data_info:
        # seg_info = data_info.get("segmentations")
        # for seg in seg_info:
        #     image_batches.append(seg.get("mask"))
        #     image_index = len(image_batches)
        #     image_info_lines.append(f"image {image_index}: {data_info.get("description")}, Slice{data_info.get("slice_number")}, {seg.get("label", "")}, Segmentation Mask")

        image_data = data_info.get("image").get("data")
        image_batches.append(image_data)
        image_index = len(image_batches)
        image_info_lines.append(f"image {image_index}: {data_info.get("description")}, Slice{data_info.get("slice_number")}, {data_info.get("classification").get("label")}, Original MRI")

        del data_info["image"]["data"]

    image_info = "\n".join(image_info_lines)
    print(f"image_info: {image_info}")

    vlm_prompt = f"""
                The image-only assessment below was produced without access to AI candidate labels.

                Image-only assessment:
                {image_info}

                Unverified AI candidate metadata:
                {json.dumps(image_data_info, indent=2, ensure_ascii=False)}

                The AI metadata contains hypotheses, not confirmed diagnoses.
                Do not affirm a candidate solely because it appears in the metadata.
                Classify each candidate as supported, not supported, or indeterminate based
                on the image-only assessment.

                If there is disagreement, prefer the image-only assessment and mark the
                candidate as unconfirmed.

                Produce a concise preliminary report with Findings, Impression, and Limitations.
                """
    print(f"vlm_prompt: {vlm_prompt}")

    chatMessage = [{"role": "user", "content": vlm_prompt, "images": image_batches}]
    vlm_response = run_vlm_generator(chatMessage)
    # vlm_response = run_openai_vlm_generator(chatMessage)

    result_text = ""
    for chunk in vlm_response:
        result_text += chunk

    return result_text

def _find_body_part(total_slices: int, target_modality: str, pixel_buffers):
    if total_slices > 5:
        if target_modality == "MR":
            target_indices = [int(total_slices * fraction) for fraction in [0.2, 0.4, 0.6, 0.8, 1.0]]
        else:
            target_indices = [int(total_slices * fraction) for fraction in [0.2, 0.4, 0.6, 0.8]]
    else:
        target_indices = list(range(total_slices))

    images_payload_array = []
    description = ""
    for slice_idx in target_indices:
        try:
            safe_idx = min(slice_idx, total_slices -1)
            matrix_np = pixel_buffers[target_modality][safe_idx]

            if isinstance(matrix_np, (int, float)) or matrix_np is None:
                print(f"[{target_modality}] 슬라이스 {safe_idx}번 데이터 유효성 실효: 스칼라 타입이 발견되어 스킵합니다.")
                continue

            plt.figure(figsize=[8, 8])
            plt.imshow(matrix_np, cmap=plt.cm.bone)
            plt.axis('off')

            memory_stream = io.BytesIO()

            plt.savefig(memory_stream, format='png', bbox_inches='tight', dpi=100)
            plt.close()

            base64_encoded = base64.b64encode(memory_stream.getvalue()).decode('utf-8')
            images_payload_array.append(base64_encoded)

            if target_modality == "CR":
                description += "This is a general X-ray (CR) view. Please evaluate the overall skeletal alignment and check for signs of dislocation."
            elif target_modality == "MR":
                description += f"This is a specific cross-sectional layer ({slice_idx}/{total_slices}) from the MRI volume. Please cross-analyze the condition of the rotator cuff tendons."
        except Exception as e:
            print(f"[target_modality] 슬라이스 {slice_idx} 랜더링 예외 발생: {e}")
            if 'plt' in locals() or 'plt' in globals():
                plt.close()

    if images_payload_array:
        vlm_prompt = """Role & Context
                        You are an expert clinical image classifier. Your sole task is to analyze the provided sequential anatomical slice images and accurately classify which joint or region of the extremities/axial skeleton is being imaged.

                        Classification Target (body_part)
                        Classify the scan into exactly one of the following uppercase categories:

                        SHOULDER (Look for the humeral head, glenoid cavity, clavicle, or acromion)

                        KNEE (Look for the femur, tibia, patella, meniscus, or cruciate ligaments)

                        HIP (Look for the femoral head, acetabulum, or pelvis)

                        ANKLE (Look for the talus, tibia, fibula, or achilles tendon)

                        WRIST (Look for the radius, ulna, carpal bones, or TFCC)

                        SPINE (Look for vertebrae, intervertebral discs, spinal cord, or vertebral canal)

                        UNKOWN (Use this if the anatomy does not clearly belong to any of the categories above)

                        Strict Formatting & Output Rules
                        Output ONLY the classification category string (e.g., SHOULDER, SPINE, etc.).

                        Do NOT include JSON formatting, markdown code blocks, explanation, or any extra text. Your entire response must consist of exactly one word from the target list.

                        Input Data
                        A representative sample of sequential slice images from the scan.
                        """.strip()

        chatMessage = [{"role": "user", "content": vlm_prompt, "images": images_payload_array}]
        vlm_response = run_vlm_generator(chatMessage)

        body_part = ""
        for chunk in vlm_response:
            if chunk:
                body_part += chunk

        return body_part

def _vlm_detail_research(total_slices: int, target_modality: str, body_part: str, pixel_buffers):
    batch_size = 20
    overlap = 5
    step = batch_size - overlap
    # vlm_text = f"[Infomation]\n\nmodality: {target_modality}\n"
    vlm_text = ""
    for start in range(0, total_slices, step):
        if start + overlap >= total_slices and start > 0:
            break
        end = min(start + batch_size, total_slices)

        yield {"status": f"{target_modality}의 {start}~{end}번째 데이터를 분석 중 입니다..."}
        batch_images = []
        for slice_idx in range(start, end):
            try:
                safe_idx = min(slice_idx, total_slices -1)
                matrix_np = pixel_buffers[target_modality][safe_idx]

                if isinstance(matrix_np, (int, float)) or matrix_np is None:
                    print(f"[{target_modality}] 슬라이스 {safe_idx}번 데이터 유효성 실효: 스칼라 타입이 발견되어 스킵합니다.")
                    continue

                plt.figure(figsize=[8,8])
                plt.imshow(matrix_np, cmap=plt.cm.bone)
                plt.axis('off')

                memory_stream = io.BytesIO()

                plt.savefig(memory_stream, format='png', bbox_inches='tight', dpi=100)
                plt.close()

                base64_encoded = base64.b64encode(memory_stream.getvalue()).decode('utf-8')
                batch_images.append(base64_encoded)
            except Exception as e:
                print(f"[target_modality] 슬라이스 {slice_idx} 랜더링 예외 발생: {e}")
                if 'plt' in locals() or 'plt' in globals():
                    plt.close()

        # research_prompt = f"""[IMPORTANT INSTRUCTION]: You are a professional radiologist.
        # Do not output any chain-of-thought or internal monologues.
        # Output ONLY the final formal comprehensive medical report text draft.
        # [Patient Medical Metadata Context]
        # This is a specific cross-sectional layer ({start}~{end}) from the MRI volume. Please cross-analyze the condition of the rotator cuff tendons.
        # Cross-reference and integrate the images from each index above to compose a detailed draft of the comprehensive medical report.
        #                     """.strip()

        research_prompt = f"""
                            # Role & Context
                            You are a professional radiologist. Your task is to analyze the provided anatomical data (or previous raw report segments) and extract ONLY the precise clinical findings to output a highly condensed summary.

                            # Rules (CRITICAL)
                            - Do NOT copy the placeholder examples in the brackets. You must replace them with ACTUAL clinical findings from the given image data.
                            - Do NOT write a long, comprehensive medical report.
                            - Do NOT output any chain-of-thought, introduction, or outro.
                            - Output ONLY the structured block below.

                            # Output Template
                            [Information]
                            Modality: {target_modality}
                            Slices: {start}~{end}
                            BodyPart: {body_part}

                            [CRITICAL RULE FOR CR/X-RAY]
                            If the detected modality is CR (X-ray), you MUST NOT describe soft-tissue details such as "tendon tears", "edema", "effusion", or "slices". Instead, limit your report to osseous structures, joint space narrowing, and alignment. Describing soft tissue on CR will be penalized as a fatal medical hallucination.

                            [Clinical Impression]
                            - Primary Structures: [State the condition of the main target structures for this anatomy (e.g., Supraspinatus for Shoulder, Meniscus/ACL for Knee, Discs for Spine, Labrum for Hip, TFCC for Wrist, Achilles/Ligaments for Ankle). Specify any tears, herniation, or degeneration. If pristine, state "Intact/Normal".]
                            - Secondary/Supporting Structures: [State the condition of surrounding ligaments, tendons, or minor muscles. Specify any abnormalities or state "Intact".]
                            - Key Associated Findings: [State key associated findings like bursitis, joint effusion, fluid collection, bone marrow edema, osteophytes/bony spurs, or canal stenosis. If none, state "None".]
                            - Overall Conclusion: [State the final core diagnosis based on this slice range, and choose exactly one treatment category from: Normal / Conservative / Surgical Evaluation]
                            """.strip()

        research_dicom = [{"role": "user", "content": research_prompt, "images": batch_images}]
        vlm_response = run_vlm_generator(research_dicom)

        # vlm_text += f"slices: {start}~{end}\n\n"
        research_text = ""
        for chunk in vlm_response:
            if chunk:
                research_text += chunk
        vlm_text += f"{research_text}\n\n"
        print(f"research_text: {research_text}")

    if vlm_text:
        print(f"vlm_text: {vlm_text}")
        yield vlm_text

def _get_rag_data(vlm_report:str):
    query_prompt = """You are generating a retrieval query for a medical knowledge base.

                    Given the structured imaging findings,

                    - Preserve all clinically significant abnormalities.
                    - Remove findings that are unlikely to improve retrieval unless they are diagnostically important.
                    - Do not invent findings.
                    - Produce one concise paragraph optimized for semantic retrieval.

                    Return only the query.
                    """.strip()
    queryMessage = [{"role": "system", "content": query_prompt}, {"role": "user", "content": vlm_report}]
    query_result = run_llm_generator(queryMessage)

    query_text = ""
    for query in query_result:
        if query:
            query_text += query
    print(f"query_text: {query_text}")
    query_list = []
    query_list.append(query_text)
    v_data = embedding_api(query_list)[0]

    sources = ["qa", "paper"]
    return RAGService.get_rag_data(v_data, sources)

def _create_graph_prompt(chunks: list[dict], relation_types: list[str], entity_types: list[str]) -> str:
    chunk_blocks = []

    for chunk in chunks:
        chunk_blocks.append(
                        f"""
            [CHUNK_ID]
            {chunk["chunk_id"]}

            [TEXT]
            {chunk["content"]}
            """
                    )

    joined_chunks = "\n\n".join(chunk_blocks)

    return f"""
            You are extracting a medical knowledge graph from multiple PubMed title-and-abstract records.

            Process each chunk independently.

            Extract only information explicitly stated in the source text.
            Do not merge or normalize entities across different chunks yet.
            Do not add external medical knowledge.



            Allowed entity types:
            {", ".join(entity_types)}

            - DISEASE:
            A diagnosed disease, disorder, syndrome, tumor, or pathological condition.

            - SYMPTOM:
            A subjective complaint reported by the patient.

            - ANATOMY:
            A normal body part, organ, bone, muscle, tendon, joint, or anatomical region.

            - IMAGING_MODALITY:
            An imaging technique such as MRI, CT, radiography, or ultrasound.

            - IMAGING_FINDING:
            An abnormal observation identified through imaging.

            - CLINICAL_FINDING:
            An abnormal observation identified through history or physical examination.

            - PROCEDURE:
            A diagnostic or therapeutic procedure performed on the patient.

            - TREATMENT:
            A therapeutic intervention or postoperative management.

            - PATIENT_CHARACTERISTIC:
            Age, sex, or other explicitly stated patient characteristics.

            Allowed relationship types and directions:
            {", ".join(relation_types)}

            - X CAUSES Y
            X: DISEASE
            Y: SYMPTOM, CLINICAL_FINDING

            - X LOCATED_IN Y
            X: DISEASE, IMAGING_FINDING, CLINICAL_FINDING
            Y: ANATOMY

            - X DETECTED Y
            X: IMAGING_MODALITY, PROCEDURE
            Y: DISEASE, IMAGING_FINDING, CLINICAL_FINDING

            - X SHOWS_FINDING Y
            X: IMAGING_MODALITY, PROCEDURE
            Y: IMAGING_FINDING, CLINICAL_FINDING

            - X TREATED Y
            X: TREATMENT, PROCEDURE
            Y: DISEASE

            - X CONFIRMS Y
            X: PROCEDURE
            Y: DISEASE, IMAGING_FINDING, CLINICAL_FINDING

            - X PRESENTS_WITH Y
            X: PATIENT_CHARACTERISTIC
            Y: SYMPTOM, CLINICAL_FINDING

            - X UNDERGOES Y
            X: PATIENT_CHARACTERISTIC
            Y: PROCEDURE

            - X RECEIVES Y
            X: PATIENT_CHARACTERISTIC
            Y: TREATMENT

            - X IS_A Y
            X: More specific concept
            Y: More general concept
            Use only when explicitly supported by the text.

            Critical rules:

            1. Use only the allowed entity types.
            2. Use only the allowed relationship types.
            3. Do not invent new entity or relationship type names.
            4. Every relationship source and target must exactly match an entity name from the same chunk's entities array.
            5. Do not use abbreviations in relationships unless the abbreviation is also the exact entity name.
            6. Do not use generic names such as "patient" when the entity is named "18-year-old girl".
            7. Add every explicitly stated relationship endpoint to the entities array.
            8. Do not create reverse duplicate relationships.
            9. Follow the relationship direction definitions exactly.
            10. Prefer the most specific entity name explicitly supported by the text.
            11. Do not infer relationships not directly stated in the text.
            12. If no valid entities or relationships exist, return empty arrays.
            13. Preserve the original chunk_id exactly.
            14. Return valid JSON only.
            15. Do not wrap the response in markdown code fences.
            16. Do not include any text before or after the JSON.

            Before returning the JSON, internally verify:

            - every relationship endpoint exists in entities
            - every relationship follows the defined direction
            - every entity type is allowed
            - every relationship type is allowed
            - no duplicate or reverse duplicate relationship exists

            Return exactly this structure:

            {{
            "results": [
                {{
                "chunk_id": "chunk id",
                "entities": [
                    {{
                    "name": "entity name",
                    "type": "ENTITY_TYPE",
                    "description": "short description grounded only in the chunk"
                    }}
                ],
                "relationships": [
                    {{
                    "source": "exact entity name",
                    "target": "exact entity name",
                    "type": "RELATION_TYPE",
                    "description": "short relationship description grounded only in the chunk"
                    }}
                ]
                }}
            ]
            }}

            Chunks:
            {joined_chunks}
            """

def _validate_graph_result(result: dict, allowed_relation_types: list[str], allowed_entity_types: list[str]):
    error_items: list[dict] = []
    valid_items = []

    results = json.loads(result)
    results = results.get("results")

    for result in results:
        entity_errors = []
        entities = result.get("entities", [])
        entity_types = [entity.get("type") for entity in entities]

        valid_entitys = []
        for index, entity_type in enumerate(entity_types):
            if entity_type not in allowed_entity_types:
                entity_errors.append({
                    "entity_index": index,
                    "error_item": entities[index],
                    "error_messege": f"허용되지 않은 엔티티 타입: {entity_type}"
                    })
            # else:
            valid_entitys.append({
                "entity_index": index,
                "entities": entities[index],
                "status": "VALID"})

        relationship_errors = []
        relationships = result.get("relationships", [])
        entity_names = [entity.get("name", "").strip() for entity in entities if entity.get("name")]
        
        valid_relationships = []
        for index, relationship in enumerate(relationships):
            source = relationship.get("source", "").strip()
            target = relationship.get("target", "").strip()
            relation_type = relationship.get("type", "").strip()

            if source not in entity_names:
                relationship_errors.append({
                    "relationship_index": index,
                    "error_item": relationships[index],
                    "error_messege": f"source 엔티티 없음: {source}"
                    })
            elif target not in entity_names:
                relationship_errors.append({
                    "relationship_index": index,
                    "error_item": relationships[index],
                    "error_messege": f"target 엔티티 없음: {target}"
                    })
            elif relation_type not in allowed_relation_types:
                relationship_errors.append({
                    "relationship_index": index,
                    "error_item": relationships[index],
                    "error_messege": f"허용되지 않은 관계 타입: {relation_type}"
                    })
            # else:
            valid_relationships.append({
                "relationship_index": index,
                "relationships": relationships[index],
                "status": "VALID"})

        if entity_errors or relationship_errors:
            error_items.append({
                "chunk_id": result.get("chunk_id"),
                "entities": entities,
                "entity_errors": entity_errors,
                "relationship_errors": relationship_errors
            })
        # else:
        valid_items.append({
            "chunk_id": result.get("chunk_id"),
            "entities": valid_entitys,
            "relationships": valid_relationships
        })

    return valid_items, error_items

def _revalidation_graph_prompt(revalidation_items: list[dict], relation_types: list[str]):
    revalidation_data = []

    for item in revalidation_items:
        revalidation_data.append(f"[CHUNK ID]\n{item.get("chunk_id")}\n\n[Original Paper]\n{item.get("metadata_content")}\n\n{item.get("revalidation_data")}")

    return f"""
You are a medical knowledge graph validator.
Your task is NOT to extract a new knowledge graph.
You are reviewing an existing knowledge graph and repairing only the invalid items.
The extracted graph is the primary source.
The original paper is provided only as evidence to verify whether the extracted graph is correct.
Never regenerate the graph from the original paper.

--------------------------------
General Rules
--------------------------------

1. Preserve every valid entity.
2. Preserve every valid relationship.
3. Modify only the supplied invalid entities or invalid relationships.
4. Never invent facts that are not explicitly stated in the original paper.
5. Never rename an existing valid entity.
6. Never modify the type of an existing valid entity.
7. Never rewrite descriptions of valid entities.
8. Never regenerate the entire graph.
9. Never regenerate entities that are already valid.
10. Never regenerate relationships that are already valid.
11. Preserve chunk_id exactly.

--------------------------------
Entity Rules
--------------------------------

Every relationship source and target MUST exactly match an entity name.
Always reuse an existing entity whenever possible.
Only create a new entity when ALL of the following are true:
- the entity is explicitly stated in the paper
- the relationship cannot be repaired using an existing entity
- the new entity is required to repair the relationship
Never create duplicate entities.

When creating a new entity, choose an entity type that is consistent with the relationship rules above.

Examples:

- Physical examination → PROCEDURE
- Histologic examination → PROCEDURE
- Computed tomography → IMAGING_MODALITY
- Magnetic resonance imaging → IMAGING_MODALITY
- Shoulder pain → SYMPTOM
- Winging of the right scapula → CLINICAL_FINDING

If an updated relationship uses an entity name that does not exist in the existing entity list, you MUST include that entity as a complete object in added_entities.
Before returning JSON, build the set:
existing entity names + added entity names
Every updated relationship source and target MUST exactly match a name in that set.
Never return an updated relationship with an unresolved source or target.

--------------------------------
Relationship Rules
--------------------------------

Only use the following relationship types.
{"\n- ".join(relation_types)}

Never create any relationship type outside this list.
Relationship source and target MUST always be entity names.
Never use relationship names as source or target.
Invalid examples:
target = "causes"
target = "shows_finding"
target = "located_in"
target = "undergoes"
target = "receives"
target = "confirms"

When adding a missing entity, its entity type must be selected only from the allowed entity types.
A PROCEDURE may use SHOWS_FINDING or CONFIRMS.
PRESENTS_WITH may only have PATIENT_CHARACTERISTIC as its source.
IMAGING_MODALITY must only be used for imaging techniques such as CT or MRI.
Histologic examination is a PROCEDURE, not an IMAGING_MODALITY.

--------------------------------
Relationship Direction Rules
--------------------------------

Correct:

Disease
    CAUSES
Symptom

Disease
    LOCATED_IN
Anatomy

Disease
    DETECTED
Imaging Modality

Procedure
    CONFIRMS
Disease

Patient
    PRESENTS_WITH
Symptom

Patient
    UNDERGOES
Procedure

Patient
    RECEIVES
Treatment

Wrong examples:

Symptom
    CAUSES
Disease

Anatomy
    LOCATED_IN
Disease

Imaging Modality
    DETECTED
Disease

Disease
    CONFIRMS
Procedure

Procedure
    UNDERGOES
Patient

Treatment
    RECEIVES
Patient

--------------------------------
Repair Policy
--------------------------------

Prefer repairing over removing.
Before removing a relationship:
1. Try replacing the source with an existing entity.
2. Try replacing the target with an existing entity.
3. Try correcting the relationship direction.
4. Try correcting the relationship type.
5. Try adding one missing entity if it is explicitly mentioned in the paper.
Only remove a relationship if it cannot be repaired.

--------------------------------
Validation Checklist
--------------------------------

Before returning the result verify:

✓ every relationship source exists in entities
✓ every relationship target exists in entities
✓ every relationship type is valid
✓ no duplicated entities
✓ no duplicated relationships
✓ no relationship name appears as source or target
✓ no invalid relationship direction exists

--------------------------------
Output Format
--------------------------------

The output fields must use these exact schemas.

added_entities:
[
  {{
    "name": "...",
    "type": "...",
    "description": "..."
  }}
]

updated_relationships:
[
  {{
    "original": {{
      "source": "...",
      "target": "...",
      "type": "..."
  }},
    "updated": {{
      "source": "...",
      "target": "...",
      "type": "...",
      "description": "..."
    }}
  }}
]

removed_relationships:
[
  {{
    "source": "...",
    "target": "...",
    "type": "..."
  }}
]

Never return plain strings inside added_entities.

Prefer updating a relationship over removing it.

A removed relationship must not also appear in updated_relationships.

For each invalid relationship, choose exactly one:
- update
- remove

Never return both actions for the same relationship.

Return JSON only.

{{
  "results": [
    {{
      "chunk_id": "...",

      "added_entities": [],

      "updated_entities": [],

      "removed_entities": [],

      "updated_relationships": [],

      "removed_relationships": []
    }}
  ]
}}


{"\n\n".join(revalidation_data)}
    """

class MedicalService:
    @staticmethod
    def get_my_mediinfo(id: int) -> list["Mediinfo"] | None:
        qeury = "SELECT * FROM mediinfo WHERE member_id=%s"
        params = (id,)

        raw_rows = execute_select_query(query=qeury, params=params)

        if not raw_rows:
            return None

        return [Mediinfo(**row) for row in raw_rows]

    @staticmethod
    def save_my_mediinfo(my_medi: Mediinfo) -> bool | None:
        query = "INSERT INTO mediinfo(member_id, modality, file_name, analyzed_text, body_part) VALUES(%s, %s, %s, %s, %s);"
        params = (my_medi.member_id, my_medi.modality, my_medi.file_name, my_medi.analyzed_text, my_medi.body_part)

        return execute_non_query(query, params)

    @staticmethod
    def get_version_info() -> list["VersionInfo"] | None:
        query = "SELECT * FROM prod_version_info"

        raw_rows = execute_select_query(query)

        if not raw_rows:
            return None

        return [VersionInfo(**row) for row in raw_rows]

    @staticmethod
    def get_raw_data() -> tuple[list[QA_RawData], list[Paper_RawData]] | None:
        query = "SELECT * FROM medical_qa_knowledge_staging ORDER BY CAST(version AS DATE) DESC;"
        qa_raw_rows = execute_select_query(query)
        if qa_raw_rows:
            qa_raw_list = [QA_RawData(**row) for row in qa_raw_rows]
        else:
            qa_raw_list = []

        query = "SELECT * FROM medical_paper_chunks_staging ORDER BY CAST(version AS DATE) DESC;"
        paper_raw_rows = execute_select_query(query)
        if paper_raw_rows:
            paper_raw_list = [Paper_RawData(**row) for row in paper_raw_rows]
        else:
            paper_raw_list = []

        return (qa_raw_list, paper_raw_list)

    @staticmethod
    def save_document(chunks: list[dict]):
        queries_params: list[tuple[str, tuple]] = []
        for chunk in chunks:
            query = "INSERT INTO graph_documents(document_id, chunk_id, chunk_index, title, abstract, content, journal, publication_year, mesh_terms, source_url)" \
            "VALUES(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT(document_id) DO NOTHING;"
            metadata = chunk.get("metadata")
            content = chunk.get("content")
            param = (chunk.get("document_id"), chunk.get("chunk_id"), chunk.get("chunk_index"), metadata.get("title"), metadata.get("abstract"), 
                     content, metadata.get("journal"), int(metadata.get("year")) if metadata.get("year") else None, 
                     json.dumps(metadata.get("mesh_terms", [])), metadata.get("source_url"))

            queries_params.append((query, param))

            query = "INSERT INTO graph_document_jobs(document_id, extraction_version, content_hash) " \
            "VALUES(%s, %s, %s) ON CONFLICT(document_id, extraction_version) DO NOTHING;"
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            param = (chunk.get("document_id"), "graph-extraction-v1", content_hash)

            queries_params.append((query, param))

        execute_transaction_query(queries_params)

    @staticmethod
    def update_document_jobs(chunks: list[dict]):
        queries_params = []
        for chunk in chunks:
            job_info = chunk.get("job_info")
            query = """
                    UPDATE graph_document_jobs SET
                    status = %s,
                    extraction_attempt_count = %s,
                    repair_attempt_count = %s,
                    last_error = COALESCE(%s, last_error),
                    last_attempt_at = COALESCE(%s, last_attempt_at),
                    completed_at = COALESCE(%s, completed_at),
                    updated_at = %s
                    WHERE document_id = %s
                    """
            param = (
                job_info.get("status"), 
                job_info.get("extraction_attempt_count"), 
                job_info.get("repair_attempt_count"), 
                job_info.get("last_error"), 
                job_info.get("last_attempt_at"),
                job_info.get("completed_at"),
                datetime.now(UTC),
                chunk.get("document_id")
                )

            queries_params.append((query, param))

        execute_transaction_query(queries_params)

    @staticmethod
    def save_rag_data(chunks: list[dict], rag_data: list[dict]):
        queries_params = []

        query = """
                UPDATE graph_document_jobs SET
                status = %s,
                extraction_attempt_count = %s,
                repair_attempt_count = %s,
                last_error = COALESCE(%s, last_error),
                last_attempt_at = COALESCE(%s, last_attempt_at),
                completed_at = COALESCE(%s, completed_at),
                updated_at = %s
                WHERE document_id = %s
                """

        entity_query = """INSERT INTO graph_entities(job_id, entity_index, name, entity_type, description, status, original_data)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (job_id, entity_index)
                            DO UPDATE SET 
                                name = EXCLUDED.name,
                                entity_type = EXCLUDED.entity_type,
                                description = EXCLUDED.description,
                                status = EXCLUDED.status
                            RETURNING job_id, entity_id, name;
                            """

        relationship_query = """INSERT INTO graph_relationships(
                                    job_id, 
                                    relationship_index, 
                                    source_entity_id, 
                                    target_entity_id, 
                                    relationship_type, 
                                    description, 
                                    status, 
                                    original_data)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (job_id, relationship_index)
                    DO UPDATE SET
                        source_entity_id=EXCLUDED.source_entity_id,
                        target_entity_id=EXCLUDED.target_entity_id,
                        relationship_type=EXCLUDED.relationship_type,
                        description=EXCLUDED.description,
                        status=EXCLUDED.status"""

        params = []
        entity_params = []
        relationship_params = []
        try:
            for chunk, rag in zip(chunks, rag_data):
                job_info = chunk.get("job_info")
                params.append((job_info.get("status"), 
                                job_info.get("extraction_attempt_count"), 
                                job_info.get("repair_attempt_count"), 
                                job_info.get("last_error"), 
                                job_info.get("last_attempt_at"),
                                job_info.get("completed_at"),
                                datetime.now(UTC),
                                chunk.get("document_id")))

                entity_list = rag.get("entities", [])
                for entity in entity_list:
                    index = entity.get("entity_index")
                    item = entity.get("entities")
                    entity_params.append((job_info.get("job_id"), 
                                        index, 
                                        item.get("name"), 
                                        item.get("type"), 
                                        item.get("description"), 
                                        entity.get("status"), 
                                        json.dumps(item)))
            
            
            execute_non_query_many(query, params)
            entity_info = execute_non_query_returning(entity_query, entity_params)
        except Exception as e:
            print(f"e: {e}")
        
        try:
            for chunk, rag in zip(chunks, rag_data):
                job_info = chunk.get("job_info")
                relationship_list = rag.get("relationships", [])
                for relationship in relationship_list:
                    index = relationship.get("relationship_index")
                    item = relationship.get("relationships")
                    source_entity_id = next((entity_id for job_id, entity_id, name in entity_info if name == item.get("source") and job_id == job_info.get("job_id")), "")
                    if not source_entity_id:
                        continue
                    target_entity_id = next((entity_id for job_id, entity_id, name in entity_info if name == item.get("target") and job_id == job_info.get("job_id")), "")
                    if not target_entity_id:
                        continue
                    relationship_params.append((job_info.get("job_id"), index, source_entity_id, target_entity_id, item.get("type"), item.get("description"), relationship.get("status"), json.dumps(item)))

            execute_non_query_many(relationship_query, relationship_params)
        except Exception as e:
            print(f"e: {e}")

    @staticmethod
    def get_document():
        query = """SELECT
                        A.document_id,
                        A.chunk_id,
                        A.chunk_index,
                        A.title,
                        A.abstract,
                        A.content,
                        A.journal,
                        A.publication_year,
                        A.mesh_terms,
                        A.source_url,

                        B.job_id,
                        B.status,
                        B.extraction_attempt_count,
                        B.repair_attempt_count,
                        B.last_error 
                    FROM graph_documents A JOIN graph_document_jobs B 
                    ON A.document_id = B.document_id 
                    WHERE B.status = 'PENDING'
                """
        document_info = execute_select_query(query)

        chunks: list[dict] = []
        for doc in document_info:
            chunks.append({
                "chunk_id": doc.get("chunk_id"),
                "document_id": doc.get("document_id"),
                "chunk_index": doc.get("chunk_index"),
                "content": doc.get("content"),
                "metadata": {
                    "pmid": doc.get("document_id"),
                    "title": doc.get("title"),
                    "abstract": doc.get("abstract"),
                    "journal": doc.get("journal"),
                    "year": doc.get("publication_year"),
                    "mesh_terms": doc.get("mesh_terms"),
                    "source_url": doc.get("source_url")
                },
                "job_info": {
                    "job_id": doc.get("job_id"),
                    "status": doc.get("status"),
                    "extraction_attempt_count": int(doc.get("extraction_attempt_count")),
                    "repair_attempt_count": int(doc.get("repair_attempt_count")),
                    "last_error": doc.get("last_error")
                }
            })

        return chunks

    @staticmethod
    def save_version_select(version: str):
        query = "INSERT INTO prod_version_info(version, active) VALUES(%s, %s) ON CONFLICT (version) DO UPDATE SET active = EXCLUDED.active"
        params = (version, True)

        result = execute_non_query(query, params)

        if result > 0:
            query = "UPDATE prod_version_info SET active = %s WHERE version != %s"
            params = (False, version)

            execute_non_query(query, params)

            query = "INSERT INTO medical_qa_knowledge_prod(question, answer, combined_content, specialty, embedding, create_at, version_id) " \
            "SELECT question, answer, combined_content, specialty, embedding, CURRENT_TIMESTAMP as create_at, (SELECT id FROM prod_version_info WHERE version = %s" \
                    ") as version_id from medical_qa_knowledge_staging WHERE version = %s"
            params = (version, version)

            execute_non_query(query, params)

            query = "INSERT INTO medical_paper_chunks_prod(document_name, page_number, chunk_index, chunk_content, embedding, create_at, version_id) " \
            "SELECT document_name, page_number, chunk_index, chunk_content, embedding, CURRENT_TIMESTAMP as create_at, (SELECT id FROM prod_version_info WHERE version = %s" \
                    ") as version_id from medical_paper_chunks_staging WHERE version = %s"
            params = (version, version)

            execute_non_query(query, params)

    @staticmethod
    def dicom_file_detaile_analyze(uploaded_file, user_id: str):
        medi_info = Mediinfo()
        medi_info.file_name = uploaded_file.name
        medi_info.member_id = user_id

        yield {"status": "DICOM파일의 분석을 시작합니다..."}
        image_data_info = dicom_analyze_process(uploaded_file)
        patientsex = image_data_info[0].get("patientsex")
        patientage = image_data_info[0].get("patientage")
        modality = image_data_info[0].get("modality")
        body_part = image_data_info[0].get("body_part")

        medi_info.modality = modality
        medi_info.body_part = body_part
        yield {"status": "DICOM파일 분석을 완료하였습니다..."}

        yield {"status": f"{len(image_data_info)}장의 이미지를 분석합니다..."}
        vlm_report = _vlm_analyze(image_data_info)
        print(f"vlm_report: {vlm_report}")
        yield {"status": "이미지를 분석이 끝났습니다..."}

        yield {"status": "분석 데이터의 재검증을 위한 데이터를 조회 합니다..."}
        rag_data = _get_rag_data(vlm_report)

        yield {"status": "재검증을 위한 데이터와 분석 데이터를 LLM에게 전송합니다..."}
        verification_prompt = f"""
                            You are a Senior Radiologist and a Medical Report Validation AI.\n
                            Your primary mission is to verify the [VLM Draft Interpretation] against the provided [Medical Guideline Reference Standard].\n\n
                            [RAG CONTEXT VALIDATION DIRECTIVE]:\n
                            - Carefully assess the semantic correlation between the [VLM Draft Interpretation] and the [Medical Guideline Reference Standard].\n
                            - IF the provided Guideline is irrelevant, inapplicable, or mismatches the anatomical site/pathology of the patient's case, you MUST COMPLETELY DISCARD the Guideline.\n
                            - Never let irrelevant guidelines alter, distort, or corrupt the accurate findings of the initial VLM draft interpretation. Depend solely on the verified imaging findings if a mismatch occurs.\n\n
                            [Medical Guideline Reference Standard]\n
                            {rag_data}\n\n
                            [Patient Metadata]\n
                            - Patient Sex: {patientsex} | Patient Age: {patientage}\n\n
                            [VLM Draft Interpretation]\n
                            {vlm_report}\n\n
                            [Action Guidelines]\n
                            1. If the draft deviates from the reference standard, contains medical distortions (hallucinations), or shows logical contradictions, correct them strictly based on the reference standard.\n
                            2. Filter out any fictional disease names or diagnoses not explicitly stated in the reference standard that are based on excessive speculation.\n
                            3. The final output must be formatted as a structured 'Final Comprehensive Medical Report' including the patient metadata.\n
                            4. Exclude all validation processes, justifications, or introductory remarks. Output ONLY the body of the 'Final Medical Report'.
                            """.strip()

        chatMessage = [{"role": "user", "content": verification_prompt}]

        llm_result = run_llm_generator(chatMessage)

        llm_text = ""
        for chunk in llm_result:
            if chunk:
                llm_text += chunk

        medi_info.analyzed_text = llm_text
        save_result = MedicalService.save_my_mediinfo(medi_info)
        if save_result:
            yield {"status": "성공적으로 분석 내용을 저장 하였습니다."}

    @staticmethod
    def dicom_file_process(uploaded_file, user_id:str):
        medi_info = Mediinfo()
        medi_info.file_name = uploaded_file.name
        medi_info.member_id = user_id

        yield {"status": "DICOM파일의 분석을 시작합니다..."}
        dicom_info = process_dicom_zip(uploaded_file)
        if dicom_info["success"]:
            yield {"status": "DICOM 분석을 완료 하였습니다..."}
            pixel_buffers = dicom_info.get("pixel_buffer")
            body_part = dicom_info.get("body_part")

            medi_info.modality = ",".join(pixel_buffers)
            medi_info.body_part = body_part

            yield {"status": "파일 전처리를 시작합니다..."}
            vlm_report = ""
            for target_modality in pixel_buffers:
                total_slices = len(pixel_buffers[target_modality])

                if total_slices == 0:
                    raise ValueError("전송받은 픽셀 버퍼 내에 슬라이스가 존재하지 않습니다.")

                if body_part == "UNKNOWN":
                    yield {"status": "문서 안에 환부 정보가 없어 환부 정보를 추론 합니다..."}
                    body_part = _find_body_part(total_slices, target_modality, pixel_buffers)
                    medi_info.body_part = body_part
                    print(f"body_part: {body_part}")

                for chunk in _vlm_detail_research(total_slices, target_modality, body_part, pixel_buffers):
                    if isinstance(chunk, dict):
                        yield chunk
                    else:
                        vlm_report += chunk

            print(f"vlm_report: {vlm_report}")
            yield {"status": "판독 데이터의 재검증 데이터를 조회 합니다..."}
            rag_data = _get_rag_data(vlm_report)

            yield {"status": "재검증을 위한 데이터와 분석 데이터를 LLM에게 전송합니다..."}
            verification_prompt = f"""
                                You are a Senior Radiologist and a Medical Report Validation AI.\n
                                Your primary mission is to verify the [VLM Draft Interpretation] against the provided [Medical Guideline Reference Standard].\n\n
                                [RAG CONTEXT VALIDATION DIRECTIVE]:\n
                                - Carefully assess the semantic correlation between the [VLM Draft Interpretation] and the [Medical Guideline Reference Standard].\n
                                - IF the provided Guideline is irrelevant, inapplicable, or mismatches the anatomical site/pathology of the patient's case, you MUST COMPLETELY DISCARD the Guideline.\n
                                - Never let irrelevant guidelines alter, distort, or corrupt the accurate findings of the initial VLM draft interpretation. Depend solely on the verified imaging findings if a mismatch occurs.\n\n
                                [Medical Guideline Reference Standard]\n
                                {rag_data}\n\n
                                [Patient Metadata]\n
                                - Patient Name: {dicom_info['patient_name']} | ID: {dicom_info['patient_id']}\n\n
                                [VLM Draft Interpretation]\n
                                {vlm_report}\n\n
                                [Action Guidelines]\n
                                1. If the draft deviates from the reference standard, contains medical distortions (hallucinations), or shows logical contradictions, correct them strictly based on the reference standard.\n
                                2. Filter out any fictional disease names or diagnoses not explicitly stated in the reference standard that are based on excessive speculation.\n
                                3. The final output must be formatted as a structured 'Final Comprehensive Medical Report' including the patient metadata.\n
                                4. Exclude all validation processes, justifications, or introductory remarks. Output ONLY the body of the 'Final Medical Report'.
                                """.strip()

            chatMessage = [{"role": "user", "content": verification_prompt}]

            llm_result = run_llm_generator(chatMessage)

            llm_text = ""
            for chunk in llm_result:
                if chunk:
                    llm_text += chunk

            medi_info.analyzed_text = llm_text
            save_result = MedicalService.save_my_mediinfo(medi_info)
            if save_result:
                yield {"status": "성공적으로 분석 내용을 저장 하였습니다."}
        else:
            yield {"status": f"실패하였습니다. {dicom_info["error"]}"}

    @staticmethod
    def run_rag_pipeline(type: str):
        entity_types = [
                "DISEASE",
                "SYMPTOM",
                "ANATOMY",
                "IMAGING_MODALITY",
                "IMAGING_FINDING",
                "CLINICAL_FINDING",
                "PROCEDURE",
                "TREATMENT",
                "PATIENT_CHARACTERISTIC",
            ]
        relation_types = [
                "CAUSES",
                "LOCATED_IN",
                "DETECTED",
                "SHOWS_FINDING",
                "TREATED",
                "DIAGNOSED",
                "IS_A",
                "PRESENTS_WITH",
                "UNDERGOES",
                "RECEIVES",
                "CONFIRMS"
            ]

        yield {"step": 1, "status": "논문 데이터 준비"}
        if type == 1:
            print("논문 데이터를 다운로드 합니다.")
            chunks = rag_data_api()
            MedicalService.save_document(chunks)
        else:
            print("논문 데이터 다운로드를 생략합니다.")

        chunks = MedicalService.get_document()
    
        yield {"step": 2, "status": "의료 Knowledge Graph 생성"}
        prompt = _create_graph_prompt(chunks, relation_types, entity_types)

        print("데이터를 Graph화 합니다.")
        message = [{"role": "user", "content": prompt}]
        response = run_llm_generator(message, True)
        yield {"step": 3, "status": "데이터 저장"}

        result = ""
        for text in response:
            if text:
                result += text

        print("데이터를 검증합니다.")
        valid_items, error_items = _validate_graph_result(result, relation_types, entity_types)

        if valid_items:
            save_data = []
            for valid_item in valid_items:
                item = next(chunk for chunk in chunks if chunk.get("chunk_id") == valid_item.get("chunk_id"))
                job_info = item.get("job_info")
                job_info["status"] = "COMPLETED"
                job_info["extraction_attempt_count"] += 1

                save_data.append(item)

            print("db저장 시작")
            MedicalService.save_rag_data(save_data, valid_items)
            print("db저장 완료")
        
        print("Graph화 완료.")
        return 
        if error_items:
            yield {"step": 4, "status": "오류 데이터 재검증"}
            print("Graph화가 잘못된 데이터를 재검증 합니다.")
            revalidation_items = []
            for error_item in error_items:
                content = next(chunk for chunk in chunks if chunk.get("chunk_id") == error_item.get("chunk_id"))
                job_info = item.get("job_info")
                job_info["extraction_attempt_count"] += 1
                job_info["repair_attempt_count"] += 1

                revalidation_items.append({
                    "chunk_id": content.get("chunk_id"),
                    "metadata_content": content.get("content"),
                    "revalidation_data": f"[Extracted Graph]\n{error_item.get("entities")} - error entitiy items\n{error_item.get("entity_errors")}\n\n- error relationship items\n{error_item.get("relationship_errors")}"
                })

        if revalidation_items:
            revalidation_prompt = _revalidation_graph_prompt(revalidation_items, relation_types)
            reval_message = [{"role": "user", "content": revalidation_prompt}]
            reval_response = run_llm_generator(reval_message, True)

            reval_result = ""
            for text in reval_response:
                if text:
                    reval_result += text

            

        print(reval_result)
        print(f"chunks: {chunks}")
        yield {"step": 5, "status": "최종 저장"}