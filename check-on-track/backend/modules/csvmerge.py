import pandas as pd

# 读取四个 CSV 文件
df1 = pd.read_csv(r"..\rawData\csvs\Active stations.csv")
df2 = pd.read_csv(r"..\rawData\csvs\Closed stations.csv")
df3 = pd.read_csv(r"..\rawData\csvs\Future stations.csv")
df4 = pd.read_csv(r"..\rawData\csvs\Suspended stations.csv")

print(df1.columns)
print(df2.columns)
print(df3.columns)
print(df4.columns)

def locationDivider(df):
    # 分割 'location' 列为城市和州全名两列
    df[['city', 'state_full']] = df['Location'].str.split(', ', expand=True)

    # 将原 'location' 列修改为只包含城市名称
    df['Location'] = df['city']

    # 定义全美各州名称到二字缩写的映射
    us_state_abbrev = {
        'Alabama': 'AL', 'Alaska': 'AK', 'Arizona': 'AZ', 'Arkansas': 'AR',
        'California': 'CA', 'Colorado': 'CO', 'Connecticut': 'CT', 'Delaware': 'DE',
        'Florida': 'FL', 'Georgia': 'GA', 'Hawaii': 'HI', 'Idaho': 'ID',
        'Illinois': 'IL', 'Indiana': 'IN', 'Iowa': 'IA', 'Kansas': 'KS',
        'Kentucky': 'KY', 'Louisiana': 'LA', 'Maine': 'ME', 'Maryland': 'MD',
        'Massachusetts': 'MA', 'Michigan': 'MI', 'Minnesota': 'MN', 'Mississippi': 'MS',
        'Missouri': 'MO', 'Montana': 'MT', 'Nebraska': 'NE', 'Nevada': 'NV',
        'New Hampshire': 'NH', 'New Jersey': 'NJ', 'New Mexico': 'NM', 'New York': 'NY',
        'North Carolina': 'NC', 'North Dakota': 'ND', 'Ohio': 'OH', 'Oklahoma': 'OK',
        'Oregon': 'OR', 'Pennsylvania': 'PA', 'Rhode Island': 'RI', 'South Carolina': 'SC',
        'South Dakota': 'SD', 'Tennessee': 'TN', 'Texas': 'TX', 'Utah': 'UT',
        'Vermont': 'VT', 'Virginia': 'VA', 'Washington': 'WA', 'West Virginia': 'WV',
        'Wisconsin': 'WI', 'Wyoming': 'WY', 'District of Columbia': 'DC'
    }

    # 根据州全名映射到州缩写，并新建一列
    df['State'] = df['state_full'].map(us_state_abbrev)

    # 删除包含全名的列
    df.drop(columns=['state_full', 'city'], inplace=True)
    return df

df2 = locationDivider(df2)

df1.rename(columns={'State or province': 'State', 'Active stations': 'Station'}, inplace=True)
df2.rename(columns={'Closed stations': 'Station'}, inplace=True)
df3.rename(columns={'Future stations': 'Station'}, inplace=True)
df4.rename(columns={'Suspended stations': 'Station'}, inplace=True)

df1["Status"] = "Active"
df2["Status"] = "Closed"
df3["Status"] = "Future"
df4["Status"] = "Suspended"

# 如果每个文件都有表头，pd.concat 默认会保留第一个文件的表头，其他文件的数据将直接追加
merged_df = pd.concat([df1, df2, df3, df4], ignore_index=True)

# 将合并后的 DataFrame 输出到一个新的 CSV 文件
merged_df.to_csv(r"..\Data\csvs\allStations.csv", index=False)

print(merged_df.describe())

print(merged_df.columns)


# 如果每个文件都有表头，pd.concat 默认会保留第一个文件的表头，其他文件的数据将直接追加
# merged_df = pd.concat([df1, df2, df3, df4], ignore_index=True)

# 将合并后的 DataFrame 输出到一个新的 CSV 文件
# merged_df.to_csv("merged.csv", index=False)
