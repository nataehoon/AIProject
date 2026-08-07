import os
import cv2

script_dir = os.path.dirname(os.path.abspath(__file__))
image_path = os.path.join(script_dir, "sample_image/gaussian_sample_noisy.png")
raw_image = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)

if raw_image is None:
    print(f"[오류] 이미지를 불러올 수 없습니다. 경로를 확인하세요: {image_path}")
    exit(1)

blurred = cv2.GaussianBlur(raw_image, (5, 5), 1.5)

    # 콜백 함수 (트랙바 움직일 때 실행)
def update_canny(val):
    # 현재 트랙바의 수치 읽기
    th1 = cv2.getTrackbarPos("Threshold1", "Canny Tuning")
    th2 = cv2.getTrackbarPos("Threshold2", "Canny Tuning")

    # 실시간 Canny 엣지 연산
    edges = cv2.Canny(blurred, th1, th2)

    # 결과 저장 (WSL 환경 대응용 파일 출력)
    cv2.imwrite(os.path.join(script_dir, "tuned_edge.png"), edges)
    print(f"[현재 수치] Threshold1: {th1}, Threshold2: {th2}")

# WSL 환경에서는 직접 파일 저장으로 확인하시되,
# 임계값을 여러 쌍으로 다르게 적용해 보며 관찰하는 것이 핵심입니다.
# 예시 1: 둔감한 설정 (노이즈 최소화)
edge_strict = cv2.Canny(blurred, 100, 200)
# 예시 2: 민감한 설정 (선 연결 위주)
edge_sensitive = cv2.Canny(blurred, 30, 90)

cv2.imwrite(os.path.join(script_dir, "sample_image/edge_strict.png"), edge_strict)
cv2.imwrite(os.path.join(script_dir, "sample_image/edge_sensitive.png"), edge_sensitive)

print("수치 조정 결과 저장 완료: edge_strict.png / edge_sensitive.png")